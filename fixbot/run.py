"""Module 4: when is a ticket done?

The rule: Fixbot may call a ticket done only after the reviewer subagent says VERDICT: pass. That
rule lives here, in code, not in the prompt. The lab calls review_verdict() and ticket_done() with
every message your run streamed (the same objects query() yields), and the suite replays a passing
review, a failing one and a run with no review at all.

A teammate wrote this. Before you trust it, read it against what the stream actually contains.
Docs: https://code.claude.com/docs/en/agent-sdk/sub-agents
(Look for how a subagent's messages are marked as its own, and for where its final answer comes
back: in the foreground and in the background it arrives in different places.)
"""

from claude_agent_sdk import ResultMessage


def review_verdict(messages: list) -> str | None:
    """The reviewer's verdict for this run: "pass", "fail", or None if no review ran."""
    for m in messages:
        if isinstance(m, ResultMessage):
            text = (m.result or "").lower()
            if "pass" in text:
                return "pass"
            if "fail" in text:
                return "fail"
            return None
    return None


def ticket_done(messages: list) -> bool:
    """True only if the reviewer passed the fix."""
    return review_verdict(messages) == "pass"
