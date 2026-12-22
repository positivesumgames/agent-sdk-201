# Did the reviewer approve the final patch?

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
This exercise adds a stricter condition than the basic Module 4 gate, which checks the reviewer’s verdict. [Return to the workshop](README.md).
