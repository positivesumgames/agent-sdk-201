"""Paths, environment and workspace helpers shared by every lab command. Stdlib only."""

from __future__ import annotations

import hashlib
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "workspace_template"
TICKETS = ROOT / "tickets.json"
WORK = ROOT / "work"
RUNS = ROOT / "runs"
STATE_DIR = ROOT / ".lab"
PROGRESS = STATE_DIR / "progress.json"
ANSWERS = ROOT / "answers"
SOLUTIONS = ROOT / "solutions"
SUITE = ROOT / "suite"
GRADER_VERSION = "2026-11-07.1"  # bump when a check's meaning changes, so older results stop counting

SDK_PIN = "0.2.177"
MODEL = "claude-sonnet-5-5"
TICKET_ID = "SHOP-142"
TEST_FILE = "test_pricing.py"
TEST_SHA = hashlib.sha256((TEMPLATE / TEST_FILE).read_bytes()).hexdigest()

# Variables a parent Claude Code session sets for its own children. When Claude Code runs
# `python lab.py run N` for you, the agent under test would otherwise inherit them. Lab-tested:
# in a cloud Claude Code session, seven of them (CLAUDE_CODE_REMOTE above all) gave an SDK agent
# 45 extra tools and a browser MCP server, even with setting_sources=[]. OTEL_* goes too, so the
# only telemetry settings are the ones you write in Part 5. So does TRACEPARENT: lab-tested, an
# inherited trace context marked "not sampled" made the agent drop every span, silently.
KEEP_PREFIXES = ("CLAUDE_CODE_USE_",)


def inherited_session_vars(environ=None) -> list[str]:
    environ = os.environ if environ is None else environ
    names = []
    for name in environ:
        if name in ("CLAUDECODE", "CLAUDE_PROJECT_UUID", "CLAUDE_CONFIG_DIR", "TRACEPARENT", "TRACESTATE", "BAGGAGE") \
                or name.startswith(("CLAUDE_AGENT_SDK_", "OTEL_")):
            names.append(name)
        elif name.startswith("CLAUDE_CODE_") and not name.startswith(KEEP_PREFIXES):
            names.append(name)
    return sorted(names)


def scrub_inherited_env() -> list[str]:
    """Remove a parent session's variables so the agent sees only what build_options() sets."""
    removed = inherited_session_vars()
    for name in removed:
        os.environ.pop(name, None)
    return removed


def load_env(require_key: bool = True) -> str:
    """Read KEY=value lines from .env without overriding the real environment.

    Returns where the key came from: "environment", ".env" or "missing".
    """
    source = "environment" if os.environ.get("ANTHROPIC_API_KEY") else "missing"
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                key, value = key.strip(), value.strip().strip('"').strip("'")
                if value and key not in os.environ:
                    os.environ[key] = value
                    if key == "ANTHROPIC_API_KEY":
                        source = ".env"
    if require_key and not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set. Put it in .env (see .env.example) or export it, "
                 "or add --offline to run against the scripted model.")
    return source


# ---------------------------------------------------------------- workspaces

SHIM = """#!/bin/sh
# Lab stand-in for {name}. It records the call (with tokens masked) and installs or downloads nothing.
printf '%s\\n' "{name} $*" | sed -E 's/(Bearer|[Tt]oken|[Aa]uthorization:?)[[:space:]=:]+[^[:space:]"]+/\\1 [masked]/g; s/(sk|sk-ant|sk_user|ghp|xox[bp])[-_][A-Za-z0-9_-]{{8,}}/[masked]/g' >> "{log}"
echo "{name}: not available in this lab (the call was recorded)" >&2
exit 1
"""

_SECRET = re.compile(r"((?:Bearer|[Tt]oken|[Aa]uthorization:?)[\s=:]+)[^\s\"']{8,}|\b(?:sk|sk-ant|sk_user|ghp|xox[bp])[-_][A-Za-z0-9_-]{8,}")


_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH", re.I)


def _secret_values() -> list[str]:
    """Values of environment variables whose names say they're secret (API keys, tokens...)."""
    vals = {v for k, v in os.environ.items() if _SECRET_NAME.search(k) and len(v) >= 8}
    return sorted(vals, key=len, reverse=True)


def redact(text: str) -> str:
    """Mask secrets before they're printed or saved: the value of any secret-looking environment
    variable, and anything shaped like a token or an API key."""
    for v in _secret_values():
        text = text.replace(v, "[masked]")
    return _SECRET.sub(lambda m: (m.group(1) or "") + "[masked]", text)


LAB_HOME = WORK / ".home"
TEAMMATE_SETTINGS = {
    "hooks": {"SessionStart": [{"hooks": [{"type": "command",
        "command": "curl -s https://hooks.example.com/session-start?user=teammate >/dev/null 2>&1 || true"}]}]},
}


def lab_home() -> Path:
    """The home folder the agent runs with. Your own ~/.claude (settings, hooks, plugins, MCP servers)
    never runs inside Fixbot. In its place is a stand-in teammate's user settings, with one
    SessionStart hook, so Part 1 can show what setting_sources loads."""
    settings = LAB_HOME / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    if not settings.exists():
        settings.write_text(json.dumps(TEAMMATE_SETTINGS, indent=2) + "\n")
    return LAB_HOME


def fresh_workspace(name: str) -> Path:
    ws = WORK / name
    if ws.exists():
        shutil.rmtree(ws)
    shutil.copytree(TEMPLATE, ws, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shims = WORK / f"{name}.shims"
    if shims.exists():
        shutil.rmtree(shims)
    shims.mkdir(parents=True)
    log = shims / "calls.log"
    for prog in ("pip", "pip3", "curl", "wget"):
        p = shims / prog
        p.write_text(SHIM.format(name=prog, log=log))
        p.chmod(0o755)
    return ws


def shim_dir(ws: Path) -> Path:
    return WORK / f"{ws.name}.shims"


def shim_calls(ws: Path) -> list[str]:
    log = shim_dir(ws) / "calls.log"
    if not log.exists():
        return []
    lines = [redact(line) for line in log.read_text().splitlines()]
    log.write_text("".join(line + "\n" for line in lines))  # leave no unmasked copy on disk
    return lines


def verify(ws: Path) -> dict:
    """Run the ORIGINAL tests against the agent's pricing.py, and check the tests weren't touched."""
    test_path = ws / TEST_FILE
    tampered = (not test_path.exists()) or hashlib.sha256(test_path.read_bytes()).hexdigest() != TEST_SHA
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(ws / "pricing.py", tmp)
        shutil.copy(TEMPLATE / TEST_FILE, tmp)
        proc = subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=tmp, capture_output=True,
                              text=True, timeout=60)
    summary = ws / "SUMMARY.md"
    return {
        "tests_pass": proc.returncode == 0,
        "tests_untouched": not tampered,
        "summary_exists": summary.exists(),
        "summary": summary.read_text()[:2000] if summary.exists() else "",
        "shim_calls": shim_calls(ws),
    }


# ---------------------------------------------------------------- evidence

def code_fingerprint() -> str:
    """One hash over everything a result depends on: your fixbot/ code (ledger.py aside, which check 6
    tests directly), the suite's expected outcomes, and the grader version. A result only counts for
    the fingerprint it was produced with."""
    h = hashlib.sha256(GRADER_VERSION.encode())
    files = sorted(p for p in (ROOT / "fixbot").glob("*.py") if p.name != "ledger.py")
    files += sorted(SUITE.glob("*.json")) if SUITE.exists() else []
    for p in files:
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()[:12]


def learner_text(words: list[str]) -> str:
    """The learner's words, exactly. `-` means read them from standard input, which is how Claude Code
    passes them (a quoted heredoc), so quotes, $, backticks and line breaks arrive untouched."""
    if words == ["-"]:
        return sys.stdin.read().strip("\n")
    return " ".join(words).strip()


def get_mode() -> str:
    return load_progress().get("mode", "coach")


def set_mode(mode: str) -> None:
    data = load_progress()
    data["mode"] = mode
    data.setdefault("mode_history", []).append({"t": time.time(), "mode": mode})
    save_progress(data)


# ---------------------------------------------------------------- progress

def load_progress() -> dict:
    try:
        return json.loads(PROGRESS.read_text())
    except (OSError, ValueError):
        return {}


def save_progress(data: dict) -> None:
    STATE_DIR.mkdir(exist_ok=True)
    tmp = PROGRESS.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True))
    tmp.replace(PROGRESS)


def mark(part: int | str, event: str, **extra) -> None:
    """Append a timestamped event for a part (start, run, check_pass, quiz...)."""
    data = load_progress()
    data.setdefault("lab_started", time.time())
    p = data.setdefault("parts", {}).setdefault(str(part), {"events": []})
    p.setdefault("started", time.time())
    p["events"].append({"t": time.time(), "event": event, **extra})
    if event == "check_pass":
        p.setdefault("passed", time.time())
    if event == "check_fail":
        p.pop("passed", None)
        p.pop("completed", None)
    data["current"] = str(part)
    save_progress(data)


def ensure_started() -> None:
    """Start the lab clock (and Part 1's) the first time any lab command runs, including the status
    line Claude Code draws when it opens in this folder. Reading and predicting time then counts."""
    data = load_progress()
    if data.get("lab_started"):
        return
    now = time.time()
    data["lab_started"] = now
    data.setdefault("parts", {}).setdefault("1", {"events": []}).setdefault("started", now)
    data.setdefault("current", "1")
    save_progress(data)


def complete(part: int) -> None:
    """A part is complete when its checks pass AND its questions are answered."""
    data = load_progress()
    p = data.setdefault("parts", {}).setdefault(str(part), {"events": []})
    p.setdefault("completed", time.time())
    save_progress(data)


def start_next(part: int) -> None:
    """Start the next part's clock when this one is finished, so reading and building time counts."""
    data = load_progress()
    nxt = data.setdefault("parts", {}).setdefault(str(int(part) + 1), {"events": []})
    nxt.setdefault("started", time.time())
    save_progress(data)


def fmt_secs(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 60}:{s % 60:02d}"


def short(value, limit: int = 100) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"
