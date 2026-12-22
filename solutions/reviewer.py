"""The reviewer subagent. Reference solution for Part 4."""

from claude_agent_sdk import AgentDefinition

REVIEWER = AgentDefinition(
    # The main agent reads the description to decide when to delegate, so say when to use it.
    description="Reviews a finished fix against its ticket and the tests. Use it once the tests pass, "
                "before writing SUMMARY.md.",
    prompt="You review a fix that another agent made. Read pricing.py and test_pricing.py, and compare "
           "them with the ticket text you're given. Check that the change does what the ticket asks and "
           "nothing more. You can't edit files. Answer with one line, VERDICT: pass or VERDICT: fail, "
           "then one sentence with the reason.",
    # Read-only. Even if you gave it Bash, the guard would still run on its calls.
    tools=["Read", "Grep", "Glob"],
    # A review is a smaller job than the fix, so it can run on a cheaper model.
    model="haiku",
    maxTurns=8,
)
