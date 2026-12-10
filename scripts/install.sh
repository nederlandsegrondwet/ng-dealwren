#!/usr/bin/env bash
# Install DealWren into .venv in this checkout. macOS and Linux.
#
#     scripts/install.sh              # find Python, make .venv, install
#     scripts/install.sh --browser    # also install Playwright's Chromium
#
# Safe to run again: it reuses a good .venv and only installs what changed.
# It never uses sudo and never downloads and runs a remote script.
#
# Options:
#   --python PATH   use this Python (3.11, 3.12 or 3.13)
#   --browser       install Playwright's Chromium without asking
#   --no-browser    skip Chromium without asking
#   --dev           also install the test tools (pip install -e '.[dev]')
#   --recreate      delete .venv first and build it again
#   -h, --help      show this help
#
# Written for the bash 3.2 that ships with macOS.

set -eu

MIN_MINOR=11   # oldest supported: 3.11
MAX_MINOR=13   # newest supported: 3.13 (keep in step with requires-python)

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$ROOT/.venv"

PYTHON=""
BROWSER="ask"
EXTRAS=""
RECREATE=0

say() { printf '%s\n' "$*"; }
step() { printf '\n==> %s\n' "$*"; }
die() { printf '\nError: %s\n' "$*" >&2; exit 1; }

usage() { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
    case "$1" in
        --python) [ $# -ge 2 ] || die "--python needs a path"; PYTHON="$2"; shift ;;
        --python=*) PYTHON="${1#--python=}" ;;
        --browser) BROWSER="yes" ;;
        --no-browser) BROWSER="no" ;;
        --dev) EXTRAS="[dev]" ;;
        --recreate) RECREATE=1 ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (try --help)" ;;
    esac
    shift
done

# Print "3.12" for a working, supported Python; print nothing otherwise.
supported_version() {
    "$1" -c "import sys; v = sys.version_info; print('%d.%d' % v[:2]) if v[0] == 3 and $MIN_MINOR <= v[1] <= $MAX_MINOR else None" 2>/dev/null || true
}

version_of() {
    "$1" -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>/dev/null || echo "unknown"
}

# Candidate interpreters, best first. Missing ones are skipped.
candidates() {
    for minor in 13 12 11; do
        v="3.$minor"
        command -v "python$v" 2>/dev/null || true
        for dir in "$HOME/.local/bin" /opt/homebrew/bin /usr/local/bin \
                   "/opt/homebrew/opt/python@$v/bin" "/usr/local/opt/python@$v/bin" \
                   "/Library/Frameworks/Python.framework/Versions/$v/bin" /usr/bin; do
            echo "$dir/python$v"
        done
        if command -v pyenv >/dev/null 2>&1; then
            pyenv_root="$(pyenv root 2>/dev/null || true)"
            if [ -n "$pyenv_root" ]; then
                for p in "$pyenv_root"/versions/"$v".*/bin/python"$v"; do echo "$p"; done
            fi
        fi
        if command -v uv >/dev/null 2>&1; then
            uv python find "$v" 2>/dev/null || true
        fi
    done
    command -v python3 2>/dev/null || true
}

find_python() {
    candidates | while IFS= read -r p; do
        [ -n "$p" ] && [ -x "$p" ] || continue
        if [ -n "$(supported_version "$p")" ]; then
            echo "$p"
            return 0
        fi
    done
}

explain_no_python() {
    found="$(command -v python3 2>/dev/null || true)"
    say ""
    say "DealWren needs Python 3.$MIN_MINOR to 3.$MAX_MINOR, and none was found."
    if [ -n "$found" ]; then
        say "Your python3 ($found) is $(version_of "$found")."
        if "$found" -c "import sys; sys.exit(sys.version_info[:2] <= (3, $MAX_MINOR))" 2>/dev/null; then
            say "That is too new: some dependencies have no ready-made packages for it"
            say "yet, so pip tries to compile them and fails."
        fi
    fi
    say ""
    say "Install Python 3.13, then run this script again:"
    case "$(uname -s)" in
        Darwin)
            say "    brew install python@3.13          # with Homebrew"
            say "    or download 3.13 from https://www.python.org/downloads/macos/" ;;
        *)
            say "    Debian/Ubuntu: sudo apt install python3.13 python3.13-venv"
            say "                   (or python3.12 / python3.11, whichever your release has)"
            say "    Fedora:        sudo dnf install python3.13" ;;
    esac
    say "    or, with uv:  uv python install 3.13"
    say ""
    say "Or point the script at one:  scripts/install.sh --python /path/to/python3.13"
}

cd "$ROOT"
[ -f pyproject.toml ] && [ -d dealwren ] || die "run this from a DealWren checkout ($ROOT has no pyproject.toml)"

# --- 1. Python ---------------------------------------------------------------
step "Finding Python 3.$MIN_MINOR to 3.$MAX_MINOR"
if [ -n "$PYTHON" ]; then
    command -v "$PYTHON" >/dev/null 2>&1 || [ -x "$PYTHON" ] || die "--python $PYTHON: not found"
    [ -n "$(supported_version "$PYTHON")" ] \
        || die "--python $PYTHON is Python $(version_of "$PYTHON"); DealWren needs 3.$MIN_MINOR to 3.$MAX_MINOR."
else
    PYTHON="$(find_python)"
    if [ -z "$PYTHON" ]; then
        explain_no_python
        exit 1
    fi
fi
say "Using $PYTHON (Python $(version_of "$PYTHON"))"

# --- 2. Virtual environment --------------------------------------------------
step "Preparing .venv"
if [ "$RECREATE" = 1 ] && [ -e "$VENV" ]; then
    say "Removing the old .venv (--recreate)"
    rm -rf "$VENV"
fi
if [ -e "$VENV" ]; then
    if [ ! -x "$VENV/bin/python" ]; then
        die ".venv exists but has no working bin/python. Run again with --recreate to rebuild it."
    fi
    have="$(supported_version "$VENV/bin/python")"
    if [ -z "$have" ]; then
        die ".venv uses Python $(version_of "$VENV/bin/python"), which DealWren doesn't support. Run again with --recreate to rebuild it with $PYTHON."
    fi
    say "Reusing .venv (Python $have)"
else
    if ! "$PYTHON" -c "import venv, ensurepip" >/dev/null 2>&1; then
        say "$PYTHON can't create virtual environments (its venv/ensurepip module is missing)."
        say "On Debian/Ubuntu install it with: sudo apt install python$(version_of "$PYTHON")-venv"
        exit 1
    fi
    "$PYTHON" -m venv "$VENV"
    say "Created .venv"
fi
VPY="$VENV/bin/python"

# --- 3. Packages -------------------------------------------------------------
# --prefer-binary: when the newest release of a dependency has no ready-made
# wheel for this machine, take the newest release that has one instead of
# compiling from source. That is the Intel Mac case: cryptography (via mcp ->
# pyjwt[crypto]) stopped shipping x86_64 macOS wheels, so pip would try a Rust
# build; with this flag it installs the last wheel. No pin in pyproject.toml,
# so other platforms, Docker and CI still get the newest versions.
# --only-binary for the packages that need a compiler fails fast with a clear
# message instead of a long, confusing build.
step "Installing DealWren and its dependencies (a minute or two)"
"$VPY" -m pip install --quiet --upgrade pip
if ! "$VPY" -m pip install --quiet --prefer-binary \
        --only-binary=cryptography,Pillow,pydantic-core \
        -e ".$EXTRAS"; then
    say ""
    say "pip could not install DealWren. If it said a package had no matching"
    say "distribution, this Python ($(version_of "$VPY")) has no ready-made build of it"
    say "for your machine ($(uname -s) $(uname -m)). Try another Python 3.$MIN_MINOR to 3.$MAX_MINOR:"
    say "    scripts/install.sh --recreate --python /path/to/python3.12"
    exit 1
fi
"$VPY" -c "import dealwren" || die "DealWren installed but does not import; see the message above."
say "Installed $("$VPY" -m pip show dealwren 2>/dev/null | sed -n 's/^Version: /dealwren /p')"

# --- 4. Browser (optional) ---------------------------------------------------
if [ "$BROWSER" = "ask" ]; then
    if [ -t 0 ]; then
        printf '\nInstall the Chromium browser for LinkedIn prospecting (about 150 MB)? [y/N] '
        read -r answer || answer=""
        case "$answer" in [yY]*) BROWSER="yes" ;; *) BROWSER="no" ;; esac
    else
        BROWSER="no"
    fi
fi
if [ "$BROWSER" = "yes" ]; then
    step "Installing Playwright's Chromium"
    "$VPY" -m playwright install chromium
else
    say ""
    say "Skipped Chromium. Add it later with: .venv/bin/python -m playwright install chromium"
fi

# --- 5. Next step ------------------------------------------------------------
say ""
say "Done. Next:"
say "    source .venv/bin/activate && dealwren setup"
