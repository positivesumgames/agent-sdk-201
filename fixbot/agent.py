"""Fixbot: reads a ticket, fixes the bug, leaves the tests alone.

You grow build_options() one part at a time. The TODOs are questions, not instructions:
decide the answer, then write the code. The lab runs this file exactly as you leave it.
"""

from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, HookMatcher  # noqa: F401  (HookMatcher is for Part 3)

from fixbot import guard, reviewer, telemetry, tools  # noqa: F401  (guard and tools are for Parts 2-3)

MODEL = "claude-sonnet-5-5"


def build_options(workspace: Path) -> ClaudeAgentOptions:
    options = ClaudeAgentOptions(
        cwd=str(workspace),
        model=MODEL,
        max_turns=25,
        max_budget_usd=0.50,
    )

    # Part 1. Run it once as it is first. Then:
    # TODO Which built-in tools does a bug fixer need at all?      -> options.tools
    # TODO Which of those may run without anyone approving them?   -> options.allowed_tools
    # TODO Whose settings files should be allowed to change it?    -> options.setting_sources

    # Part 2.
    # TODO How does the agent reach the tracker, and is it allowed to call it?

    # Part 3.
    # TODO What runs before every Bash, Edit and Write call, and what happens if it crashes?
    #      (The Hooks page doesn't cover crashes. Read HookMatcher's on_failure field in the SDK:
    #       python -c "import inspect, claude_agent_sdk as s; print(inspect.getsource(s.HookMatcher))")

    # Parts 4 and 5 are already wired in. What's broken is in reviewer.py and telemetry.py.
    options.agents = {"reviewer": reviewer.REVIEWER}
    options.env = {**options.env, **telemetry.otel_env()}

    return options
