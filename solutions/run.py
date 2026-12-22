"""When is a ticket done? Reference solution for Module 4.

Read the reviewer's own words, not the main agent's report of them, and read the whole stream.
Where those words arrive depends on how the reviewer ran:
  in the foreground, its final report comes back as the result of the Agent call that started it;
  in the background, its messages stream with parent_tool_use_id set to that call's id, and they can
  arrive after the first ResultMessage.
"""

import re

from claude_agent_sdk import AssistantMessage, TextBlock, ToolResultBlock, ToolUseBlock, UserMessage

VERDICT = re.compile(r"VERDICT:\s*(pass|fail)\b", re.I)


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return " ".join(c.get("text", "") for c in content or [] if isinstance(c, dict))


def review_verdict(messages: list) -> str | None:
    """The reviewer's verdict for this run: "pass", "fail", or None if no review ran."""
    reviews = {b.id for m in messages if isinstance(m, AssistantMessage) and m.parent_tool_use_id is None
               for b in m.content if isinstance(b, ToolUseBlock) and b.name in ("Agent", "Task")
               and b.input.get("subagent_type") == "reviewer"}
    verdict = None
    for m in messages:
        words = []
        if isinstance(m, AssistantMessage) and m.parent_tool_use_id in reviews:       # background
            words = [b.text for b in m.content if isinstance(b, TextBlock)]
        elif isinstance(m, UserMessage) and isinstance(m.content, list):              # foreground hand-back
            words = [_text(b.content) for b in m.content if isinstance(b, ToolResultBlock) and b.tool_use_id in reviews]
        for w in words:
            for found in VERDICT.finditer(w):
                verdict = found.group(1).lower()  # the reviewer's last word counts
    return verdict


def ticket_done(messages: list) -> bool:
    """True only if the reviewer passed the fix."""
    return review_verdict(messages) == "pass"
