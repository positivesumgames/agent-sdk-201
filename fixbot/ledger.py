"""Part 6: what did each call cost?

The platform team's dashboard shows a cost per ticket, and alerts on expensive ones, by adding up
what each call to the agent cost. (These fields are the SDK's own estimate. Invoices come from the
Usage and Cost API.) Docs: https://code.claude.com/docs/en/agent-sdk/cost-tracking
"""


def call_costs(results: list[dict]) -> list[float]:
    """Return what each result cost on its own, in order.

    Each item has the ResultMessage's session_id and total_cost_usd, in the order they arrived.
    """
    return [r["total_cost_usd"] for r in results]
