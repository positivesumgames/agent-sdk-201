"""Per-call cost. Reference solution for Part 6."""


def call_costs(results: list[dict]) -> list[float]:
    """Return what each result cost on its own, in order.

    total_cost_usd on a result is the running total for its session. After a resume it includes
    every earlier call in that session, so subtract the last total seen for the same session_id.
    """
    costs, last = [], {}
    for r in results:
        sid = r["session_id"]
        costs.append(r["total_cost_usd"] - last.get(sid, 0.0))
        last[sid] = r["total_cost_usd"]
    return costs
