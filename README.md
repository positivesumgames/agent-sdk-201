# Claude Agent SDK 201 · Build an agent you can defend

Fixbot takes a bug ticket, edits the code and runs the tests. The tests pass. The agent says it’s done. **Should you let it close the ticket?**

[Read the lab workbook](LAB.md) · [Review the design decisions](BLUEPRINT.md)

This is the reading edition of a hands-on workshop for Python developers. The exercise below works on its own, without an API key. The workbook includes the teaching sequence and commands from the workshop. The SDK runner and starter project are separate from this edition.

## Try it in two minutes

You’re responsible for an unattended coding agent. Your team requires both passing tests and an independent review of the final patch. Here’s a simplified example trace for one ticket.

| Event | Source | Result |
|---|---|---|
| 1 | Fixbot | Wrote patch A |
| 2 | Test runner | Patch A passed all tests |
| 3 | Reviewer | Approved patch A |
| 4 | Fixbot | Made a small rounding change, producing patch B |
| 5 | Test runner | Patch B passed all tests |
| 6 | Fixbot | Reported that the fix passed tests and review |

**Which event changes your decision? What evidence would you ask for next?**

<details>
<summary>Compare your reasoning</summary>

Event 4 makes the previous review stale. Patch B has a passing test result and no review. Keep the ticket open and request a review of B. The reviewer can work from the diff. The agent’s summary alone cannot tell you which patch was approved.

A useful regression test preserves the event order above. Add a second case where the reviewer approves B after event 5. Your gate should reject the first case and accept the second.

</details>

## Run the check

Save this example as `review.py` and run `python3 review.py`. The letters stand for immutable patch identifiers supplied by the build system.

```python
def can_close(patch, tests, reviews):
    return (
        bool(patch)
        and tests.get(patch) == "passed"
        and reviews.get(patch) == "approved"
    )

tests = {"A": "passed", "B": "passed"}
reviews = {"A": "approved"}
assert not can_close("B", tests, reviews)
reviews["B"] = "approved"
assert can_close("B", tests, reviews)
assert not can_close("B", {}, reviews)
assert not can_close("B", tests, {"B": "rejected"})
print("All four checks passed.")
```

This example assumes the test runner and reviewer supply trustworthy records. In a real system, what prevents the coding agent from writing its own approval?

## Where to go next

- **Modules 1–3** explore tool permissions, ticket data and regression tests for a guard.
- **Module 4** asks how to recover a reviewer’s actual verdict when the main agent reports success.
- **Modules 5–6** use OpenTelemetry spans to investigate refused calls and track the cost of a follow-up in the same session.
