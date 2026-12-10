"""Carrying an install over from Sellbird (or Harvey, Sellbird's older name).

DealWren is a fork of Sellbird. Someone switching a Sellbird clone over to
DealWren (``git remote set-url`` and ``git pull``) has their own files under
the old names (``sellbird.local.yaml``, ``data/sellbird.db`` and its log, or
the Harvey-era ``harvey.*`` equivalents), and may set ``SELLBIRD_*`` or
``HARVEY_*`` environment variables. This module moves those across once,
quietly and safely, so the switch never looks like lost data:

- A file is renamed only when nothing exists under the new name. Nothing of
  the user's is overwritten or deleted; a conflict is reported and left for a
  person. (A dead process's pidfile is the one thing removed.)
- Nothing moves while an old process is still running from this folder,
  because it would keep writing to the old files.
- ``SELLBIRD_X`` (then ``HARVEY_X``) is honoured when ``DEALWREN_X`` is
  unset, and never wins over it.
"""

from __future__ import annotations

import os
from pathlib import Path

from dealwren.paths import PROJECT_ROOT

# Older names first by preference: a Sellbird file wins over a Harvey one.
OLD_NAMES = ("sellbird", "harvey")
NEW_NAME = "dealwren"
# Relative to the project root, with {} for the name. SQLite's -wal and -shm
# files belong to the database and move with it, or recent writes are lost.
_PATTERNS = ("{}.local.yaml", "data/{}.db", "data/{}.db-wal", "data/{}.db-shm", "data/{}.log")
FILES = [(p.format(old), p.format(NEW_NAME)) for old in OLD_NAMES for p in _PATTERNS]
OLD_PIDS = [f"data/{old}.pid" for old in OLD_NAMES]
# Left when files moved, so the dashboard can say so once, for people who
# only ever open the dashboard and never see the terminal.
WELCOME = "data/renamed-to-dealwren"
ENV_PREFIXES_OLD, ENV_PREFIX_NEW = ("SELLBIRD_", "HARVEY_"), "DEALWREN_"


def adopt_legacy_env(environ=os.environ) -> list[str]:
    """Copy each ``SELLBIRD_X`` / ``HARVEY_X`` to ``DEALWREN_X`` where that is
    unset. Returns the new names it set, so a command can mention them once."""
    adopted = []
    for prefix in ENV_PREFIXES_OLD:
        for name, value in list(environ.items()):
            if not name.startswith(prefix):
                continue
            new = ENV_PREFIX_NEW + name[len(prefix):]
            if new not in environ:
                environ[new] = value
                adopted.append(new)
    return sorted(adopted)


def _old_process_running(root: Path) -> int | None:
    from dealwren.pidfile import pid_alive, read_pid
    for rel in OLD_PIDS:
        pid = read_pid(root / rel)
        if pid and pid_alive(pid):
            return pid
    return None


def migrate_files(root: Path = PROJECT_ROOT) -> list[str]:
    """Rename this install's Sellbird- or Harvey-era files. Returns one line
    per thing done or left alone, for the caller to show; empty when there
    was nothing."""
    pending = [(root / old, root / new) for old, new in FILES if (root / old).exists()]
    if not pending:
        return []
    pid = _old_process_running(root)
    if pid:
        return [f"Sellbird is still running here (process {pid}). Stop it, then run "
                f"DealWren again to move its files over."]
    notes = []
    for old, new in pending:
        # Forward slashes on every OS, so the notes read the same as the docs.
        old_name, new_name = old.relative_to(root).as_posix(), new.relative_to(root).as_posix()
        if new.exists():
            notes.append(f"Left {old_name} alone: {new_name} already exists. "
                         f"Compare them and keep the one you want.")
            continue
        try:
            old.rename(new)
        except OSError as e:
            notes.append(f"Couldn't move {old_name} to {new_name}: {e.strerror or e}")
            continue
        notes.append(f"Moved {old_name} to {new_name}.")
    if any(n.startswith("Moved ") for n in notes):
        _leave_welcome(root)
    # A stale pidfile from a process that has stopped means nothing now.
    for rel in OLD_PIDS:
        try:
            (root / rel).unlink(missing_ok=True)
        except OSError:
            pass
    return notes


def _leave_welcome(root: Path) -> None:
    try:
        (root / WELCOME).parent.mkdir(parents=True, exist_ok=True)
        (root / WELCOME).write_text("Sellbird's files moved to DealWren's names. "
                                    "The dashboard says so once, then deletes this.\n",
                                    encoding="utf-8")
    except OSError:
        pass  # only a notice; never let it stop a run


def welcome_pending(root: Path | None = None) -> bool:
    """True until the dashboard's "Now running as DealWren" notice is dismissed."""
    return ((root or PROJECT_ROOT) / WELCOME).exists()


def dismiss_welcome(root: Path | None = None) -> None:
    try:
        ((root or PROJECT_ROOT) / WELCOME).unlink(missing_ok=True)
    except OSError:
        pass
