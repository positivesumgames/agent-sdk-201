"""The tracker tool. Reference solution for Part 2."""

import json
from pathlib import Path

from claude_agent_sdk import create_sdk_mcp_server, tool

TICKETS = Path(__file__).resolve().parent.parent / "tickets.json"


@tool(
    "get_ticket",
    "Look up a ticket in the shop's tracker by its ID, such as SHOP-142. "
    "Returns the title, the description and the acceptance criteria.",
    {"ticket_id": str},
)
async def get_ticket(args):
    ticket_id = str(args.get("ticket_id", "")).strip().upper()
    ticket = json.loads(TICKETS.read_text()).get(ticket_id)
    if ticket is None:
        # Write the error yourself. If this raised instead, the SDK would still report it to the model,
        # but as the bare exception text: "'SHOP-999'" for a KeyError, or worse for a database error.
        return {"content": [{"type": "text", "text": f"No ticket called {ticket_id!r}. IDs look like SHOP-142."}],
                "is_error": True}
    return {"content": [{"type": "text", "text": json.dumps(ticket, indent=1)}]}


# The agent sees this tool as mcp__tracker__get_ticket: mcp__<server name>__<tool name>.
tracker = create_sdk_mcp_server("tracker", tools=[get_ticket])
