"""Fixbot: reads a ticket, fixes the bug, leaves the tests alone.

Reference solution. `python lab.py skip N` copies the parts up to N into fixbot/agent.py.
"""

from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, HookMatcher

from fixbot import guard, reviewer, telemetry, tools

MODEL = "claude-sonnet-5-5"


def build_options(workspace: Path) -> ClaudeAgentOptions:
    options = ClaudeAgentOptions(
        cwd=str(workspace),
        model=MODEL,
        max_turns=25,
        max_budget_usd=0.50,
    )

    # >>> part 1
    # What the agent can use at all. Agent stays in so the reviewer in Part 4 can run.
    options.tools = ["Read", "Grep", "Glob", "Edit", "Write", "Bash", "Agent"]
    # What runs without asking. Nobody is here to ask, so anything not listed is denied.
    options.allowed_tools = ["Read", "Grep", "Glob", "Edit", "Write", "Bash"]
    # Don't let ~/.claude/settings.json on whoever's machine this runs on change the agent.
    options.setting_sources = []
    # <<< part 1

    # >>> part 2
    options.mcp_servers = {"tracker": tools.tracker}
    options.allowed_tools.append("mcp__tracker__get_ticket")
    # <<< part 2

    # >>> part 3
    # on_failure="block": if the guard itself crashes, the call is denied instead of let through.
    options.hooks = {
        "PreToolUse": [HookMatcher(matcher="Bash|Edit|Write|NotebookEdit", hooks=[guard.guard], on_failure="block")],
    }
    # <<< part 3

    # Parts 4 and 5 come wired in. The fixes are in reviewer.py and telemetry.py.
    options.agents = {"reviewer": reviewer.REVIEWER}
    options.env = {**options.env, **telemetry.otel_env()}

    return options
