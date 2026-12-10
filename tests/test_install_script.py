"""scripts/install.sh and the supported-Python range stay usable and in step."""

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import dealwren

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "install.sh"
BASH = shutil.which("bash")

needs_bash = pytest.mark.skipif(
    BASH is None or sys.platform == "win32", reason="needs bash (macOS/Linux)"
)


def script_text():
    return SCRIPT.read_text()


def test_script_exists_and_is_executable():
    assert SCRIPT.is_file()
    if sys.platform != "win32":
        assert os.access(SCRIPT, os.X_OK)
    assert script_text().startswith("#!/usr/bin/env bash\n")


@needs_bash
def test_script_parses():
    subprocess.run([BASH, "-n", str(SCRIPT)], check=True)


@needs_bash
def test_help_runs_without_installing(tmp_path):
    out = subprocess.run(
        [BASH, str(SCRIPT), "--help"], capture_output=True, text=True, check=True
    ).stdout
    for flag in ("--python", "--browser", "--no-browser", "--recreate"):
        assert flag in out


def fake_checkout(tmp_path):
    """A throwaway checkout, so nothing can touch this repo's .venv."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "dealwren").mkdir()
    (tmp_path / "pyproject.toml").write_text("")
    shutil.copy2(SCRIPT, tmp_path / "scripts" / "install.sh")
    return tmp_path / "scripts" / "install.sh"


@needs_bash
def test_refuses_an_unsupported_python(tmp_path):
    script = fake_checkout(tmp_path)
    # Answers every version probe like a Python 3.15 would.
    fake = tmp_path / "python3.15"
    fake.write_text('#!/bin/sh\ncase "$2" in *"<="*) ;; *) echo 3.15 ;; esac\n')
    fake.chmod(0o755)
    proc = subprocess.run(
        [BASH, str(script), "--python", str(fake)], capture_output=True, text=True
    )
    assert proc.returncode == 1
    assert "is Python 3.15; DealWren needs 3.11 to 3.13" in proc.stderr
    assert not (tmp_path / ".venv").exists()


@needs_bash
def test_refuses_a_missing_python(tmp_path):
    script = fake_checkout(tmp_path)
    proc = subprocess.run(
        [BASH, str(script), "--python", str(tmp_path / "nope")],
        capture_output=True, text=True,
    )
    assert proc.returncode == 1 and "not found" in proc.stderr
    assert not (tmp_path / ".venv").exists()


@needs_bash
def test_rejects_unknown_options(tmp_path):
    proc = subprocess.run(
        [BASH, str(fake_checkout(tmp_path)), "--bogus"], capture_output=True, text=True
    )
    assert proc.returncode == 1 and "unknown option" in proc.stderr


def test_script_is_safe():
    code = [l for l in script_text().splitlines() if not l.lstrip().startswith("#")]
    for line in code:
        # sudo only ever appears in advice printed for the user.
        if "sudo" in line:
            assert line.strip().startswith("say "), line
        assert not re.search(r"(curl|wget)\b.*\|\s*(ba|z)?sh\b", line), line
    assert "--prefer-binary" in "\n".join(code)
    assert "source .venv/bin/activate && dealwren setup" in script_text()


def test_script_range_matches_pyproject_and_guard():
    text = script_text()
    lo = int(re.search(r"^MIN_MINOR=(\d+)", text, re.M).group(1))
    hi = int(re.search(r"^MAX_MINOR=(\d+)", text, re.M).group(1))
    assert (3, lo) == dealwren.MIN_PYTHON
    assert (3, hi) == dealwren.MAX_PYTHON
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["requires-python"] == f">=3.{lo},<3.{hi + 1}"


def test_ci_matrix_is_inside_the_supported_range():
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    versions = re.search(r"python:\s*\[([^\]]*)\]", workflow).group(1)
    for v in re.findall(r"3\.(\d+)", versions):
        assert dealwren.python_problem((3, int(v))) is None, v


def test_docs_point_at_the_script():
    readme = (ROOT / "README.md").read_text()
    claude = (ROOT / "CLAUDE.md").read_text()
    assert "scripts/install.sh" in readme
    assert "scripts/install.sh" in claude
    # The manual commands stay as a fallback.
    assert "pip install --prefer-binary -e ." in readme
    assert "pip install --prefer-binary -e ." in claude


def test_dockerfile_installs_libatomic():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert re.search(r"apt-get install[^\n]*\\\n\s*[^\n]*\blibatomic1\b", dockerfile)


@pytest.mark.parametrize("version", [(3, 11), (3, 12), (3, 13)])
def test_supported_pythons_have_no_problem(version):
    assert dealwren.python_problem(version) is None


@pytest.mark.parametrize("version", [(3, 9), (3, 10)])
def test_old_python_is_explained(version):
    message = dealwren.python_problem(version, "/usr/bin/python3")
    assert f"3.{version[1]}" in message and "/usr/bin/python3" in message
    assert "3.11 to 3.13" in message and "brew install python@3.13" in message


@pytest.mark.parametrize("version", [(3, 14), (3, 15)])
def test_new_python_is_explained(version):
    message = dealwren.python_problem(version, "/usr/local/bin/python3")
    assert f"3.{version[1]}" in message
    assert "3.11 to 3.13" in message and "scripts/install.sh" in message


def test_guard_module_parses_on_old_python():
    # The guard must reach its own message on 3.9, so the module may use no
    # syntax newer than 3.9 (no `X | Y` annotations, no match statements).
    import ast

    source = (ROOT / "dealwren" / "__init__.py").read_text()
    ast.parse(source, feature_version=(3, 9))
    assert "|" not in "".join(
        ast.unparse(node.returns) for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef) and node.returns is not None
    )
