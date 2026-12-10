"""DealWren — the open-source outreach platform that runs on your Claude or Codex subscription."""

import sys

# Supported Pythons, oldest and newest. Keep in step with requires-python in
# pyproject.toml and MIN_MINOR/MAX_MINOR in scripts/install.sh.
MIN_PYTHON = (3, 11)
MAX_PYTHON = (3, 13)


def python_problem(version=None, executable=None):
    """Say what is wrong with this Python for DealWren, or None if it is fine.

    Plain syntax only: this has to run, and explain itself, on the system 3.9
    that `python3 -m venv` uses on macOS.
    """
    version = tuple(sys.version_info[:2] if version is None else version[:2])
    executable = sys.executable if executable is None else executable
    have = "%d.%d (%s)" % (version[0], version[1], executable)
    if version < MIN_PYTHON:
        return (
            "DealWren needs Python 3.11 to 3.13, but this is " + have + ". "
            "On macOS `python3` is the system 3.9. Rebuild the venv from a "
            "newer Python:\n"
            "    brew install python@3.13\n"
            "    rm -rf .venv && scripts/install.sh"
        )
    if version > MAX_PYTHON:
        return (
            "DealWren supports Python 3.11 to 3.13, and this is " + have + ". "
            "Some dependencies have no ready-made packages for it yet. If "
            "something fails, rebuild the venv from Python 3.13:\n"
            "    rm -rf .venv && scripts/install.sh"
        )
    return None


# Fail with a sentence someone can act on, not a SyntaxError from deep inside
# a module. A Python newer than we test on only gets a warning: if the
# install worked, DealWren may well run.
_problem = python_problem()
if _problem and sys.version_info[:2] < MIN_PYTHON:  # pragma: no cover
    raise RuntimeError(_problem)
if _problem:  # pragma: no cover
    import warnings

    warnings.warn(_problem, RuntimeWarning, stacklevel=2)
del _problem

# DealWren forks Sellbird (once called Harvey). Honour SELLBIRD_*/HARVEY_* settings before any
# module reads its DEALWREN_* counterpart at import time (see dealwren/legacy.py).
from dealwren.legacy import adopt_legacy_env  # noqa: E402

LEGACY_ENV = adopt_legacy_env()
