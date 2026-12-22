"""`python lab.py doctor`: find setup problems before they cost you lab time."""

from __future__ import annotations

import os
import platform
import shutil
import sys

from . import common as C


def run(live: bool = False) -> None:
    problems = 0

    def ok(label):
        print(f"  ✓ {label}")

    def bad(label, fix):
        nonlocal problems
        problems += 1
        print(f"  ✗ {label}\n      {fix}")

    def note(label):
        print(f"  · {label}")

    print("Checking your setup\n")
    v = sys.version_info
    if v >= (3, 10):
        ok(f"Python {v.major}.{v.minor}")
    else:
        bad(f"Python {v.major}.{v.minor}", "The Agent SDK needs Python 3.10 or newer. See README, step 1.")
    if sys.prefix == sys.base_prefix:
        bad("not in a virtual environment", "Run: source .venv/bin/activate   (see README, step 2)")
    else:
        ok("virtual environment active")
    try:
        import claude_agent_sdk
        ver = getattr(claude_agent_sdk, "__version__", "?")
        if ver == C.SDK_PIN:
            ok(f"claude-agent-sdk {ver}")
        else:
            bad(f"claude-agent-sdk {ver}, the lab is pinned to {C.SDK_PIN}",
                "Run: pip install -r requirements.txt   (behavior differs between versions)")
    except ImportError:
        bad("claude-agent-sdk isn't installed", "Run: pip install -r requirements.txt")
    if platform.system() == "Windows":
        bad("native Windows", "Run the lab inside WSL (Ubuntu): see the Windows steps in README.md. "
            "The agent's shell and the lab's stand-ins assume Linux or macOS.")
    else:
        wsl = "microsoft" in platform.release().lower()
        ok(f"{'WSL ' if wsl else ''}{platform.system()} {platform.machine()}")
        if wsl and str(C.ROOT).startswith("/mnt/"):
            note("the lab is on the Windows drive (/mnt/...). It works, but it's slow. "
                 "Copying it to your Linux home folder is faster (README, Windows step 3).")

    source = C.load_env(require_key=False)
    if source == "missing":
        note("no ANTHROPIC_API_KEY. Put it in .env (cp .env.example .env) or export it. Without one, add "
             "--offline to every run: a scripted model drives the real engine, for free.")
    else:
        ok(f"ANTHROPIC_API_KEY is set (from {source}; not shown)")

    inherited = C.inherited_session_vars()
    if inherited:
        note(f"{len(inherited)} variable(s) from a parent Claude Code session are set: {', '.join(inherited[:5])}"
             f"{'…' if len(inherited) > 5 else ''}. The lab removes them before each run so your agent "
             "only sees what you configure.")
    user_settings = os.path.expanduser("~/.claude/settings.json")
    if os.path.exists(user_settings):
        note("you have ~/.claude/settings.json. The agent never sees it: the lab gives Fixbot its own "
             "home folder (work/.home), with a stand-in teammate's settings. Part 1 shows why.")
    from .runner import port_free
    if port_free(4318):
        ok("port 4318 is free for the lab's trace collector")
    else:
        bad("cannot bind localhost:4318", "Check local network permissions and whether another collector is listening.")
    if shutil.which("claude"):
        note("Claude Code is installed. Open it in this folder to work with the lab's coach (see LAB.md).")
    else:
        note("Claude Code isn't on PATH. That's fine: every part works with an editor and a terminal.")

    if live and source == "missing":
        note("skipped the live API call: there's no key")
    if live and source != "missing" and problems == 0:
        import anthropic
        try:
            r = anthropic.Anthropic().messages.create(model=C.MODEL, max_tokens=5,
                                                      messages=[{"role": "user", "content": "Say ok."}])
            ok(f"one live API call to {C.MODEL} worked ({r.usage.input_tokens + r.usage.output_tokens} tokens)")
        except Exception as e:
            bad("the live API call failed", f"{type(e).__name__}: {C.short(str(e), 200)}")

    print()
    if problems:
        print(f"{problems} thing(s) to fix before you start.")
        sys.exit(1)
    print("All set. Open LAB.md and start Part 1." + ("" if live else "  (Add --live to test your key with one tiny call.)"))
