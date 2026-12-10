"""Switching a clone from Sellbird (or Harvey, its older name) to DealWren must
never lose data.

Covers the file moves (dealwren/legacy.py), SELLBIRD_* / HARVEY_* settings,
keys left in the keychain under Sellbird, and the packaging.
"""

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import dealwren.legacy as legacy
from tests.test_dashboard_live_status import client, env  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parent.parent


def _old_install(root: Path, name: str = "sellbird", *, db=b"old db", local=b"product: old\n"):
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / f"{name}.db").write_bytes(db)
    (root / "data" / f"{name}.log").write_text("log\n")
    (root / f"{name}.local.yaml").write_bytes(local)


# ── files ──


@pytest.mark.parametrize("name", ["sellbird", "harvey"])
def test_moves_an_old_install_to_the_new_names(tmp_path, name):
    _old_install(tmp_path, name)
    (tmp_path / "data" / f"{name}.db-wal").write_bytes(b"recent writes")

    notes = legacy.migrate_files(tmp_path)

    assert (tmp_path / "data" / "dealwren.db").read_bytes() == b"old db"
    assert (tmp_path / "data" / "dealwren.db-wal").read_bytes() == b"recent writes"
    assert (tmp_path / "data" / "dealwren.log").exists()
    assert (tmp_path / "dealwren.local.yaml").read_bytes() == b"product: old\n"
    assert not (tmp_path / "data" / f"{name}.db").exists()
    assert f"Moved data/{name}.db to data/dealwren.db." in notes


def test_a_sellbird_file_wins_over_a_harvey_one(tmp_path):
    _old_install(tmp_path, "sellbird", db=b"sellbird db")
    _old_install(tmp_path, "harvey", db=b"harvey db")

    notes = legacy.migrate_files(tmp_path)

    assert (tmp_path / "data" / "dealwren.db").read_bytes() == b"sellbird db"
    assert (tmp_path / "data" / "harvey.db").read_bytes() == b"harvey db"
    assert any("Left data/harvey.db alone" in n for n in notes)


def test_nothing_to_do_says_nothing(tmp_path):
    assert legacy.migrate_files(tmp_path) == []


def test_runs_once(tmp_path):
    _old_install(tmp_path)
    legacy.migrate_files(tmp_path)
    assert legacy.migrate_files(tmp_path) == []


def test_never_overwrites_a_file_under_the_new_name(tmp_path):
    _old_install(tmp_path)
    (tmp_path / "dealwren.local.yaml").write_text("product: new\n")

    notes = legacy.migrate_files(tmp_path)

    assert (tmp_path / "dealwren.local.yaml").read_text() == "product: new\n"
    assert (tmp_path / "sellbird.local.yaml").read_bytes() == b"product: old\n"
    assert any("Left sellbird.local.yaml alone" in n for n in notes)
    # The files without a conflict still move.
    assert (tmp_path / "data" / "dealwren.db").exists()


@pytest.mark.parametrize("name", ["sellbird", "harvey"])
def test_waits_while_the_old_process_is_still_running(tmp_path, monkeypatch, name):
    _old_install(tmp_path)
    (tmp_path / "data" / f"{name}.pid").write_text("4242")
    monkeypatch.setattr("dealwren.pidfile.pid_alive", lambda pid: pid == 4242)

    notes = legacy.migrate_files(tmp_path)

    assert notes == ["Sellbird is still running here (process 4242). Stop it, then run "
                     "DealWren again to move its files over."]
    assert (tmp_path / "data" / "sellbird.db").exists()
    assert not (tmp_path / "data" / "dealwren.db").exists()


def test_clears_a_dead_processes_pidfile(tmp_path, monkeypatch):
    _old_install(tmp_path)
    (tmp_path / "data" / "sellbird.pid").write_text("4242")
    monkeypatch.setattr("dealwren.pidfile.pid_alive", lambda pid: False)

    legacy.migrate_files(tmp_path)

    assert not (tmp_path / "data" / "sellbird.pid").exists()
    assert (tmp_path / "data" / "dealwren.db").exists()


# ── settings ──


def test_old_settings_fill_in_unset_dealwren_ones():
    env = {"SELLBIRD_HUMANIZER_SKILL": "/sb/skill.md", "HARVEY_HUMANIZER_SKILL": "/hv/skill.md",
           "HARVEY_WEBHOOK_SECRET": "s", "SELLBIRD_UID": "501", "DEALWREN_UID": "1000",
           "PATH": "/bin"}

    adopted = legacy.adopt_legacy_env(env)

    assert adopted == ["DEALWREN_HUMANIZER_SKILL", "DEALWREN_WEBHOOK_SECRET"]
    assert env["DEALWREN_HUMANIZER_SKILL"] == "/sb/skill.md"  # Sellbird beats Harvey
    assert env["DEALWREN_WEBHOOK_SECRET"] == "s"
    assert env["DEALWREN_UID"] == "1000"  # the new name always wins


def test_old_setting_reaches_a_module_that_reads_it_at_import():
    code = "import dealwren.humanize as h; print(h.SKILL_PATH)"
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("HARVEY_", "SELLBIRD_", "DEALWREN_"))}
    env["SELLBIRD_HUMANIZER_SKILL"] = "/old/skill.md"
    out = subprocess.run([sys.executable, "-c", code], env=env, cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    assert Path(out.strip()) == Path("/old/skill.md")  # Windows prints \old\skill.md


def test_a_key_saved_by_sellbird_is_still_found():
    from dealwren.secrets import MemorySecretBackend, SecretStore
    backend = MemorySecretBackend()
    backend.set_password("sellbird", "mailbox:smtp", "old-secret")
    store = SecretStore(backend=backend, env={})
    assert store.get("mailbox:smtp") == "old-secret"
    backend.set_password("dealwren", "mailbox:smtp", "new-secret")
    assert store.get("mailbox:smtp") == "new-secret"  # DealWren's own key wins


# ── packaging ──


def test_package_declares_only_the_dealwren_command():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert project["project"]["name"] == "dealwren"
    assert project["project"]["scripts"] == {"dealwren": "dealwren.cli:main"}


def test_old_files_stay_out_of_git():
    ignored = set((ROOT / ".gitignore").read_text().splitlines())
    assert {"sellbird.local.yaml", "sellbird.local.yaml.*", "harvey.local.yaml",
            "data/", "*.db"} <= ignored


# ── the dashboard says it once ──


def test_moving_files_leaves_the_dashboard_notice(tmp_path):
    _old_install(tmp_path)
    legacy.migrate_files(tmp_path)
    assert legacy.welcome_pending(tmp_path)
    legacy.dismiss_welcome(tmp_path)
    assert not legacy.welcome_pending(tmp_path)
    legacy.dismiss_welcome(tmp_path)  # twice is fine


def test_no_notice_when_nothing_moved(tmp_path):
    assert legacy.migrate_files(tmp_path) == []
    assert not legacy.welcome_pending(tmp_path)


def test_no_notice_when_every_file_was_left_alone(tmp_path):
    (tmp_path / "sellbird.local.yaml").write_text("product: old\n")
    (tmp_path / "dealwren.local.yaml").write_text("product: new\n")
    legacy.migrate_files(tmp_path)
    assert not legacy.welcome_pending(tmp_path)


def test_the_dashboard_shows_the_notice_until_dismissed(client, tmp_path, monkeypatch):
    root = tmp_path / "install"
    root.mkdir()
    _old_install(root)
    legacy.migrate_files(root)
    monkeypatch.setattr(legacy, "PROJECT_ROOT", root)
    assert client.get("/api/rename-notice").json() == {"show": True}
    assert client.post("/api/rename-notice/dismiss").json()["success"]
    assert client.get("/api/rename-notice").json() == {"show": False}
