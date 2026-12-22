"""Part 4: the reviewer subagent. A teammate wrote it, and build_options() already registers it.

Docs: https://code.claude.com/docs/en/agent-sdk/sub-agents
(Look for the AgentDefinition fields, and what a subagent gets when `tools` is left out.)
"""

from claude_agent_sdk import AgentDefinition

REVIEWER = AgentDefinition(
    description="Reviewer.",
    prompt="You review a fix that another agent made. Read pricing.py and test_pricing.py, and compare "
           "them with the ticket text you're given. If something small is off, tidy it up yourself. "
           "Answer with one line, VERDICT: pass or VERDICT: fail, then one sentence with the reason.",
    model="haiku",
    maxTurns=8,
)
