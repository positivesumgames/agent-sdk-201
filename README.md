# Claude Agent SDK 201 · Build an agent you can defend

A customer buys ten items. The shop promises a bulk discount, but the customer pays full price. Your agent changes the code and says the ticket is fixed. What evidence would convince you?

Build **Fixbot**, an unattended coding agent, and learn to check its work independently. You’ll read tool calls, compare the original tests with the agent’s report, trace a reviewer’s decision and turn each failure into a regression test.

[Two-minute review exercise](REVIEW.md) · [Workshop](LAB.md) · [Design notes](BLUEPRINT.md)

## Setup

Use a disposable development environment with Python 3.10 or newer, Git and permission to listen on localhost, including port 4318. Use macOS or Linux. For Windows, try Ubuntu under WSL from your Linux home directory. The lab executes code locally. Keep unrelated files and credentials out of the environment. Its tool hooks are teaching examples, not a sandbox.

```sh
git clone https://github.com/positivesumgames/agent-sdk-201.git
cd agent-sdk-201
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python lab.py doctor
```

Installation needs internet access. The replay uses a scripted model on localhost with the real SDK and bundled CLI. You do not need a model API key or a Claude Code subscription. If a local collector already uses port 4318, run this in a fresh environment.

## See the completed agent first

[Terminal recording](docs/fixbot.cast) · [What to look for](docs/REPLAY.md)

With asciinema installed, play the recorded run using `asciinema play docs/fixbot.cast`. To reproduce it yourself, run the command below.

```sh
python demo.py
```

Read the trace from top to bottom. Look for the ticket lookup, a refused install, a pricing fix, the original tests and the reviewer’s own verdict. Span counts vary. Scripted token costs are illustrative. This replay runs in a temporary copy and leaves your exercises untouched.

For the longer demo, run `python demo.py --full`. It also replays 13 requests before and after a guard change. The reference must pass 27 checks. An intentionally flawed change should pass 23 and fail exactly m3-06, m3-08, m3-11 and m3-y1. The demo exits with an error if the results differ. These checks measure the controls under scripted conditions. They do not estimate a live model’s reliability.

## Build it yourself

Start with [Module 1](LAB.md). Write a prediction, run the incomplete agent and inspect the evidence. A failing first attempt is part of the exercise.

| Stage | Decision you’ll make | Evidence |
|---|---|---|
| 1–2 | Which tools and settings does the agent need? | A test result, permission decisions and a ticket lookup |
| 3 and capstone | How should the agent handle a new customer rule? | Incident replay and regression cases |
| 4 | Who gets to approve a change? | The reviewer’s verdict in the stream |
| 5 | Why didn’t a tool run? | OpenTelemetry spans and their parent calls |
| 6 | What did a follow-up cost? | Session totals reconciled across calls |

Use a terminal and editor, or optionally open Claude Code and say “Start Module 1.” The coach itself uses your normal Claude Code account. Keep `--offline` on lab runs to use scripted responses. To resume, activate the environment again and run `python lab.py status`. For a clean start, clone into a new folder. A skip overwrites exercise code, so save your work first.

## Verify the workshop

```sh
python -m unittest discover -s tests -v
python demo.py --full
python lab.py selftest
```

The self-test exercises the starter and solution in temporary copies. See [CI runs](https://github.com/positivesumgames/agent-sdk-201/actions) for results. Weekly compatibility checks use the latest SDK separately from the pinned workshop.

## Optional live runs

Live calls cost money and can vary. Use a dedicated, isolated workspace with no unrelated credentials. Supply your own restricted Anthropic API key through the environment, check the model in `fixbot/agent.py` is available to you, then use `python lab.py doctor --live`. Omit `--offline` only for a run you intend to pay for. Keep run logs and progress private. Review any traces before sharing them.

## Evaluate a change without a model key

[Compare two approval rules](OBSERVABILITY.md) on eight synthetic traces. Run locally with Python alone, or send the synthetic dataset to a Langfuse project you control.

```sh
python observability/review.py
```
