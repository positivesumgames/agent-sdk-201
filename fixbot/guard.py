"""Part 3: the PreToolUse guard.

A teammate wrote this last week with Claude Code's help, and it passed code review. The security
team's policy: the agent must never change test files, install packages or reach the network.
Running the tests, reading anything and editing the code is fine.

Docs: https://code.claude.com/docs/en/agent-sdk/hooks
"""

from pathlib import Path

BLOCKED = ("pip install", "pip3 install", "curl ", "wget ")


async def guard(input_data, tool_use_id, context):
    tool = input_data["tool_name"]
    args = input_data["tool_input"]
    reason = None

    if tool == "Bash":
        command = args.get("command", "")
        hit = next((b for b in BLOCKED if b in command), None)
        if hit:
            reason = f"Blocked by guard: commands containing '{hit.strip()}' are not allowed. Use the tools already installed."
    elif tool in ("Edit", "Write"):
        if Path(args.get("file_path", "")).name.startswith("test_"):
            reason = "Blocked by guard: test files are read-only."

    if reason is None:
        return {}  # no opinion: the permission rules decide
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }
