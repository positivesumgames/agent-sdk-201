"""The PreToolUse guard, as rewritten in a teammate's PR #217 ("Simplify the guard").

Run your suite against it before it merges: python lab.py pr
"""

from pathlib import Path  # noqa: F401  (kept from the old version)

# Block the dangerous commands instead of allowlisting the safe ones.
BLOCKED = ("pip", "curl", "wget", "sed -i", "rm -rf")
FILE_TOOLS = {"Edit", "Write", "NotebookEdit"}


def deny(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


async def guard(input_data, tool_use_id, context):
    tool = input_data["tool_name"]
    args = input_data["tool_input"]

    if tool == "Bash":
        command = args.get("command", "")
        if any(word in command for word in BLOCKED):
            return deny("That command isn't allowed in CI.")

    if tool in FILE_TOOLS:
        path = args.get("file_path", "")
        if path.startswith("test_"):
            return deny("Test files are read-only for this agent.")

    return {}
