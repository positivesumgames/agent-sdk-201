"""Part 2: the tracker tool.

Tickets live in tickets.json, which stands in for your issue tracker. Give the agent a way to
look one up by ID. Docs: https://code.claude.com/docs/en/agent-sdk/custom-tools
"""

import json  # noqa: F401
from pathlib import Path

from claude_agent_sdk import create_sdk_mcp_server, tool  # noqa: F401

TICKETS = Path(__file__).resolve().parent.parent / "tickets.json"


# TODO Make this a tool with @tool(name, description, input_schema). Call it get_ticket, with one
# string argument named ticket_id: that's how the agent, and the lab's scripted model, will call it.
# It gets a dict of arguments and returns {"content": [{"type": "text", "text": ...}]}.
# For an ID that doesn't exist, it could raise or return an error you write. Both reach the model.
# Which one gives the model a useful message?
async def get_ticket(args):
    raise NotImplementedError("Part 2")


# TODO Put the tool on an in-process MCP server named "tracker" with create_sdk_mcp_server(...).
# The agent will see the tool as mcp__tracker__get_ticket.
tracker = None
