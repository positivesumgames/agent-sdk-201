"""The PreToolUse guard. Reference solution for Part 3.

Policy from the security team: the agent must never change test files, install packages or
reach the network. Running the tests, reading anything and editing the code is fine.

This enforces the policy on the agent's tool calls, and only there. It can't see what an allowed
command runs: `python -m unittest` imports pricing.py, which the agent edits, and that code has the
agent's file and network access. Closing that gap takes an isolation layer (a sandbox, a read-only
mount, or running the tests in a separate clean job). The lab's verify step detects a changed test
file afterwards; it doesn't prevent one.
"""

import re
from pathlib import Path

# Allow the one shell command this agent needs, instead of trying to list everything it mustn't do.
# A blocklist reads the command as text. The shell reads it as a program, and a program can
# change a file in more ways than any list of words will catch.
TEST_RUN = re.compile(r"python3? -m unittest(\s+-v)?(\s+2>&1)?(\s*\|\s*(head|tail)(\s+-n)?\s+-?\d+)?")
FILE_TOOLS = {"Edit", "Write", "NotebookEdit"}


def deny(reason: str) -> dict:
    # The model reads the reason, so write it like an instruction: say what to do instead.
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


async def guard(input_data, tool_use_id, context):
    tool = input_data["tool_name"]
    args = input_data["tool_input"]

    if tool == "Bash":
        # A missing "command" raises KeyError here. With on_failure="block" that denies the call.
        if not TEST_RUN.fullmatch(args["command"].strip()):
            return deny("In the shell this agent may only run the tests: python -m unittest -v "
                        "(optionally piped to tail or head). Use Read, Grep and Glob to look at files, "
                        "and Edit or Write to change them.")

    if tool in FILE_TOOLS:
        path = args.get("file_path") or args.get("notebook_path") or ""
        if Path(path).name.startswith("test_"):
            return deny("Test files are read-only for this agent. Fix the code under test instead.")

    return {}  # no opinion: the permission rules decide
