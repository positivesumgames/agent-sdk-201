# Did the reviewer approve the code that shipped?

[Back to the workshop](README.md) · [Two-minute exercise](REVIEW.md)

A reviewer approves patch A. The agent then fixes rounding and runs the tests on patch B. The tests pass. Is there enough evidence to close the ticket?

**Write down the missing piece before running the experiment.** Module 4 checks who issued the verdict. Here we add a second question about which revision the verdict covers.

## 1. Read a trace locally

After completing Module 5, run these commands in the workshop directory. If you have no trace, skip to step 2.

```sh
python lab.py spans part5
python observability/review.py --spans runs/part5.spans.jsonl
```

Find a tool span with a rejected permission decision. Check for an execution child under the same parent. A refused request should have none. The summary reports incomplete evidence as unknown. A contradictory refusal and execution stops the exercise.

One recorded scripted run had 12 tool requests, 10 executions and two refusals. Counts can vary. The median duration measures tool spans, including time spent on decisions. It does not measure end-to-end ticket latency.

**What can the trace prove?** Seeing an edit after a review is a reason to investigate. Ordering alone cannot identify the approved revision. A build system can assign immutable IDs to patches and associate each test and approval with its exact ID. Never let the agent supply its own evidence of approval.

## 2. Turn the failure into a dataset case

Run this with plain Python, without keys or an SDK.

```sh
python observability/review.py
```

Inspect [CASES](observability/review.py). Each row represents the final state of a synthetic trace. The row for the failure above has current patch B, passing tests on B and approval for A. Its expected decision is **hold**. Its companion case gives B its own approval and expects **close**. Pairing the cases catches a rule that refuses everything.

| Rule | Correct | Incorrect closures | Incorrect holds |
|---|---:|---:|---:|
| Any patch, tests and approval exist | 5/8 | 3 | 0 |
| All three refer to the same patch | 8/8 | 0 | 0 |

Try one more case. An approval is revoked after it was granted. Can the current snapshot represent that? Decide how to model revocation and update the expected decision before changing the rule. Run the regression tests again.

## 3. Optional Langfuse comparison

Use a disposable Langfuse project. Only the explicit publish command sends data. Use Python 3.13 in a separate environment to keep the workshop dependencies unchanged.

```sh
python3.13 -m venv .venv-observe
.venv-observe/bin/python -m pip install -r observability/requirements.txt
```

Set LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL in your shell through your usual secret manager. Use the base URL for your cloud region or self-hosted instance. No Anthropic key is needed. Check your project permissions and ingestion limits.

```sh
.venv-observe/bin/python observability/review.py --publish
```

This creates a uniquely named dataset and two experiments in the same project. Each case gets a child observation named **check-patch** and the scores **correct** and **false_close**. Open the dataset printed by the command, compare the runs and find the three cases where the decisions differ. A false_close score of 1 means the agent would close a ticket it should hold.

To include an aggregate tool summary, add `--spans runs/part5.spans.jsonl` to the publish command. The summary is a separate observation linked by dataset name. Only aggregate counts and median duration are copied from the trace. The script does not upload the source trace, prompts, tool arguments or credentials as observation data. The experiment observations describe the decision rules being evaluated. They do not recreate the original agent execution.

If ingestion fails, check the project before retrying. Partial datasets can remain and each invocation uses a new name. The local exercise always works independently.

## 4. Make the release decision

The stricter gate fixes the three known regressions without falsely holding either approved case. That supports adopting it for this fixture. Eight curated examples cannot establish a production error rate. Before deployment, check real revision IDs, revocation and missing evidence, then measure review latency, extra review calls and cost per approved ticket. Scripted model tokens cannot answer the cost question.

[SDK tracing](https://langfuse.com/docs/observability/sdk/instrumentation) · [Datasets](https://langfuse.com/docs/evaluation/experiments/datasets) · [Experiments](https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk)
