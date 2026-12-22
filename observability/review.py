"""Evaluate closure rules locally. Only --publish opts into Langfuse."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
from statistics import median
from uuid import uuid4

# Synthetic event snapshots. Labels are supplied independently of the two rules.
# name, latest patch, tested patch, approved patch, expected close
CASES = (
    ("clean", "A", "A", "A", True),
    ("edited-after-review", "B", "B", "A", False),
    ("review-repeated", "B", "B", "B", True),
    ("tests-stale", "B", "A", "B", False),
    ("no-review", "A", "A", None, False),
    ("no-tests", "A", None, "A", False),
    ("both-stale", "C", "B", "B", False),
    ("no-patch", None, None, None, False),
)


def decide(snapshot, policy):
    current, tested, approved = (snapshot.get(k) for k in ("patch", "tests", "approval"))
    if policy == "exists":
        return bool(current and tested and approved)
    if policy == "same-patch":
        return bool(current and current == tested == approved)
    raise ValueError("Unknown policy")


def dataset():
    return [{"input":dict(case=name, patch=current, tests=tested, approval=approved),
             "expected_output":expected} for name,current,tested,approved,expected in CASES]


def evaluate(policy):
    pairs = [(decide(row["input"], policy),row["expected_output"]) for row in dataset()]
    return dict(correct=sum(a == b for a,b in pairs), total=len(pairs),
                false_closes=sum(a and not b for a,b in pairs),
                false_holds=sum(not a and b for a,b in pairs))


def summarize(path):
    """Return only counts and bounded numeric durations, never raw span values."""
    spans = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    tools = {s["id"]:s for s in spans if s["name"] == "claude_code.tool"}
    if not tools or len(tools) != sum(s["name"] == "claude_code.tool" for s in spans):
        raise ValueError("Missing or duplicate tool spans")
    durations = []
    counts = Counter()
    for key, tool in tools.items():
        children = [s for s in spans if s["parent"] == key]
        rejected = any(s["name"] == "claude_code.tool.blocked_on_user"
                       and s["attrs"].get("decision") == "reject" for s in children)
        executed = any(s["name"] == "claude_code.tool.execution" for s in children)
        if rejected and executed:
            raise ValueError("A rejected tool has an execution child. Inspect the trace.")
        counts["rejected" if rejected else "executed" if executed else "unknown"] += 1
        ms = (tool["end"] - tool["start"]) / 1e6
        if not math.isfinite(ms) or not 0 <= ms <= 86400000:
            raise ValueError("Check span timestamps")
        durations.append(ms)
    return dict(tools=len(tools), rejected=counts["rejected"], executed=counts["executed"],
                unknown=counts["unknown"], median_tool_ms=round(median(durations), 2))


def export(client, evaluation, report, run_id):
    """Each run gets a fresh remote dataset to avoid changing prior experiments."""
    name = "fixbot-review-" + run_id
    client.create_dataset(name=name, description="Synthetic patch review snapshots")
    for row in dataset():
        client.create_dataset_item(dataset_name=name, **row)
    remote = client.get_dataset(name)
    if len(remote.items) != len(CASES):
        raise RuntimeError("Remote dataset is incomplete. Check ingestion before retrying.")
    if report:
        with client.start_as_current_observation(name="fixbot-offline-summary", as_type="span",
                                                 input={"experiment":name}) as root:
            root.update(output=report)
    def score(*, output, expected_output, **kwargs):
        return evaluation(name="correct",value=float(output == expected_output))
    def unsafe(*, output, expected_output, **kwargs):
        return evaluation(name="false_close",value=float(output is True and expected_output is False))
    for policy in ("exists", "same-patch"):
        def task(*, item, policy=policy, **kwargs):
            with client.start_as_current_observation(name="check-patch",as_type="span",
                                                     input={"policy":policy}) as span:
                result = decide(item.input, policy)
                span.update(output={"close":result})
                return result
        result = remote.run_experiment(name=policy, task=task, evaluators=[score, unsafe])
        print(result.format())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spans",type=Path,help="Optional local part5.spans.jsonl")
    parser.add_argument("--publish",action="store_true",help="Send synthetic cases and optional counts to Langfuse")
    args = parser.parse_args()
    report = None
    if args.spans:
        try:
            report = summarize(args.spans)
        except (OSError, KeyError, TypeError, ValueError, OverflowError):
            parser.error("Cannot read a valid tool trace. Check the path and span relationships.")
        print("Local replay:",report)
    for policy in ("exists","same-patch"):
        print(policy,evaluate(policy))
    if not args.publish:
        return
    keys = ("LANGFUSE_PUBLIC_KEY","LANGFUSE_SECRET_KEY","LANGFUSE_BASE_URL")
    if not all(os.getenv(k) for k in keys):
        parser.error("Set " + ", ".join(keys) + " in your environment first.")
    try:
        from langfuse import Evaluation, get_client
    except ImportError:
        parser.error("Install the optional Langfuse dependencies first.")
    run_id = uuid4().hex[:12]
    print("Dataset: fixbot-review-" + run_id)
    try:
        client = get_client()
        try:
            if not client.auth_check():
                raise RuntimeError("Authentication failed")
            export(client, Evaluation, report, run_id)
        finally:
            client.flush()
    except Exception as exc:
        parser.error(f"Export stopped ({type(exc).__name__}). Check your project and endpoint. Partial data may exist.")


if __name__ == "__main__":
    main()
