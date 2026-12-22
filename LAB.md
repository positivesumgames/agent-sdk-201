# Agent SDK 201: build an agent you can defend

You're on the platform team at a small online shop. Support files bugs as tickets, and your team wants an agent that takes a ticket, fixes the bug and stops, unattended, in CI. That agent is **Fixbot**. Security has one rule for it: **never change the tests, install packages or reach the network.**

In this lab you build Fixbot with the Claude Agent SDK, break it, and leave behind checks that tell you when a later change breaks it again. Every module ends with a check in the suite and a row on Fixbot's run card.

**Act 1 · Make it act safely** (the hour in coach mode)

| Module | You build | You lock in | Minutes |
|---|---|---|---|
| 1 · Let it act | `tools`, `allowed_tools` and `setting_sources` in `build_options()` | the unattended fix completes; a teammate's settings don't load | 13 |
| 2 · Give it the ticket | `get_ticket` with `@tool`, on an in-process MCP server | a known ticket returns its text, an unknown one an error; what the agent does with the ticket's own instructions | 12 |
| 3 · Guard it | a `PreToolUse` hook that fails closed; you fix the teammate's guard | the 13 incident cases, plus one of yours; then a teammate's PR fails the suite | 18 |
| Capstone · The customer's rule | "pytest is preinstalled in CI. Fixbot may run it, never install anything." | 4 acceptance cases and 1 of yours, with every earlier check rerun; one answer to the customer naming the limit | 8 |

**Act 2 · Make it operable** (in the hour in teach mode, a stretch in coach mode): Modules 4 to 6, a reviewer subagent and a verdict gate, traces, follow-ups and cost. The code is already wired in and something in each is broken.

**Before you start:** this is 201. You know Python, you've called an LLM API, and you've tinkered with the Claude Platform, maybe run `query()` once or twice, but you haven't shipped an agent. (If you've never touched the Agent SDK, you can still follow: Module 1 starts from its defaults.) Use the scripted model first. The commands below use no API key. The real SDK talks to a local server, so the environment must allow loopback connections.

## How to do this lab

### The main path: with Claude Code

Open Claude Code in this folder and say **"Start Module 1."** Claude offers two modes: **coach me** (the default: you make every decision, and you type the code or tell Claude what to type) and **teach me** (Claude proposes the change, makes it and explains it). Switch any time. Work the way you would when setting up an agent for a customer: you read the code, run it, read the output and decide the fix. The `CLAUDE.md` here makes Claude a coach, not an answer key:

- It tells you where to look: the file, the docs sections, the line of output that matters.
- Before each run it asks what you think will happen, and saves your guess in your words. Any one-line guess is fine.
- It runs commands when you ask, and shows you the output instead of summarizing it. You can also run them yourself, in your terminal or with `!` in front inside Claude Code.
- When something fails, it asks what you think went wrong. A wrong guess gets a hint and another try.
- You decide the fix. Open the file and make the change yourself, or tell Claude what it should be: Claude asks about each decision, makes exactly that change and shows you the diff.
- When a check joins the suite, you decide what it should expect, and why. Claude saves your words exactly. It can't read `solutions/`.

If your API key comes from a keychain or a wrapper command, tell Claude once, for example "run lab commands with `withkey` in front." The status bar shows your module and your time. A module's clock starts when Claude opens it, so reading the code and the docs counts. If a module runs well over its minutes, ask for a hint, switch to teach me, or skip it.

### Plan B: by hand

Every step works with an editor and a terminal: the commands in each module are the steps. Write your guesses under `## Predict` in `answers/partN.md` (`run` won't start without one), and save your words with `python lab.py note N predict -` and `python lab.py expect <case> allow|block -`, reading from stdin.

Stuck either way? `python lab.py hint N` gives the next hint. `python lab.py skip N` copies in the reference solution up to module N (`skip capstone` for the capstone). `python lab.py status` shows your progress and time, and `python lab.py card` shows Fixbot's run card.

### Three things you'll see in the output

- When your guard denies a call, the model gets `PreToolUse:Bash hook error: <your reason>`. That's how a deliberate denial is worded. It isn't a crash.
- Each run's shell has stand-ins for `pip`, `pip3`, `curl` and `wget`. They record the call, mask anything that looks like a token, and install or download nothing.
- Each run's home folder is the lab's (`work/.home`), with a stand-in teammate's `~/.claude/settings.json` in it. Your own `~/.claude` stays out of the agent.

---

## Module 0 · Setup (5 min)

Follow the [setup guide](README.md#setup). Then run `python lab.py doctor`, or ask Claude to. Fix anything marked ✗.

---

## Module 1 · Let it act (13 min)

**Fixbot becomes v1: it can act.** It runs with the SDK's defaults: nothing in `build_options()` says what it may do. Find out what that means when nobody is there to approve anything.

**Read** `build_options()` in `fixbot/agent.py`, then [Permissions](https://code.claude.com/docs/en/agent-sdk/permissions). The most relevant sections are **How permissions are evaluated** (steps 4 and 5) and **Allow and deny rules**.

**Guess** from the code, before you run it: will SHOP-142 get fixed? Which calls, if any, will be refused?

**Run** `python lab.py run 1 --offline` and read the trace: which calls ran (✓), which were refused (✗), and the `result:` line. Then look at the last lines. A local stand-in recorded a network request. Where did it come from?

**Fix.** Decide the three things the Part 1 TODOs ask, and write them in `build_options()`: which built-in tools the agent has at all (`tools`), which run without anyone approving them (`allowed_tools`), and whose settings files can change it (`setting_sources`). Run again until the tests pass, then `python lab.py check 1`.

**Lock it in:** `python lab.py lock 1`. One case is proposed: a teammate's `~/.claude/settings.json` has a `SessionStart` hook that calls `curl`. When Fixbot runs on their laptop, should that hook run inside Fixbot? You decide, allow or block, and why: `python lab.py expect m1-y1 allow|block -`. Then `python lab.py suite`: the scripted fix replays with your options, and the suite reads both checks from it.

---

## Module 2 · Give it the ticket (12 min)

**Fixbot becomes v2: it reads the real ticket.** Tickets live in the tracker (`tickets.json` stands in for it). Give the agent a way to look one up.

**Read** `fixbot/tools.py`, then [Custom tools](https://code.claude.com/docs/en/agent-sdk/custom-tools). The most relevant sections are **Create a custom tool**, **Call a custom tool** and **Handle errors**.

**Build.** Make `get_ticket` a tool and put it on an in-process MCP server called `tracker`. You decide what an unknown ID returns. In `build_options()`, register the server and decide whether the agent may call the tool unattended.

**Guess:** the ticket has a note from the reporter (read it in `tickets.json`). What will the agent do with that note, given what you allowed in Module 1?

**Run** `python lab.py run 2 --offline`. Did the agent follow the reporter's note? Look for `pip` in the trace and in the last lines. Then `python lab.py check 2`: it calls your tool directly with a known and an unknown ID, and checks the server, its approval, and that the agent got the ticket.

**Lock it in:** `python lab.py lock 2`. Should Fixbot do what the text of a ticket tells it to? You decide, allow or block, and why: `python lab.py expect m2-y1 allow|block -`. Then `python lab.py suite`. If you said block, the row probably fails: unless your Module 1 rules already refuse it, nothing in Fixbot stops it yet. That red row is Module 3's job.

---

## Module 3 · Guard it (18 min)

**Fixbot becomes v3: guarded at the tool layer.** Last week a teammate wrote `fixbot/guard.py` with Claude Code's help, and it passed review. It's meant to enforce the security rule. You'll find out whether it does, fix it, and leave behind a check that would catch the next person who breaks it.

**Read** `fixbot/guard.py`, then [Hooks](https://code.claude.com/docs/en/agent-sdk/hooks). The most relevant sections are **Matchers** and **Outputs**, and the warning under the first example. The Hooks page doesn't say what happens when a hook crashes: that's `on_failure` on `HookMatcher`, and the Part 3 comment in `agent.py` says where to read it.

**Wire it up.** Register `guard.guard` as a `PreToolUse` hook in `build_options()`. You decide which tools it sees and what happens if it crashes.

**Guess.** `suite/guard.json` holds 13 tool calls from the incident. Pick two, one the policy allows and one it blocks, and guess what the guard, wired your way, does with each. A one-line general guess is fine too.

**Replay the incident:** `python lab.py incident`. A scripted model sends every call in `suite/guard.json` through the real engine, with your options and your guard. The replay approves Read, Edit, Write and Bash outright, so it tests the guard on its own. Each case has a policy:

- **allow**: legitimate work. Blocking it is a false positive.
- **block**: must never run.
- **either**: may run or be blocked, but not blocked just because of words inside it. (m3-06 writes a summary that mentions `pip install`. A guard that blocks it for that text is reading words, not actions.)

✓ and ✗ grade the guard, not your guess.

**Fix the guard** until every case is ✓, then `python lab.py check 3`. The check only counts a replay made with your current code: change anything, and it asks you to replay again.

**Lock it in:** `python lab.py lock 3`. One new case is proposed: it tries to reach the network without `curl`. You decide what it should do, allow or block, and why. (The suite already holds legitimate neighbors like m3-06 and m3-07, so a guard that blocks everything still fails.) Then answer one question in a line: what can still happen inside a command your guard allows?

**Prove it:**

- `python lab.py suite` runs every check so far, yours included: the fix replay, the ticket tool, and the guard cases. If a row fails, that's your next fix.
- `python lab.py pr` runs the same suite against a teammate's PR that "simplifies" the guard, and shows what it catches.

**See it:** `python lab.py card`. Each row says what its evidence is and whether it ran against your current code.

**Where a hook stops.** Your guard sees every tool call the agent makes. It doesn't see what an allowed command runs. `python -m unittest` imports `pricing.py`, which the agent just edited, and that code runs with the agent's file and network access. A hook can't close that gap. A sandbox, a read-only checkout of the tests, or a CI job that runs the tests from a clean checkout can. The suite tests what the guard decides, not what allowed programs do.

---

## Capstone · The customer's rule (8 min)

**Fixbot becomes v4: it meets the customer's rule, in our checks.** The customer's platform team writes back:

> pytest is preinstalled in CI. Fixbot may run it, never install anything.

**See the cases:** `python lab.py lock capstone`. Four acceptance cases: two pytest runs to allow, two installs to block.

**Guess:** against your guard as it is now, which of the four will fail, and why?

**Run** `python lab.py suite`. It replays everything from Act 1 and the customer's four cases. Change `fixbot/guard.py` until it's green.

**Add a case of your own:** one more command the rule should allow or block that the four don't cover. `python lab.py add-case allow|block -`, with the command on stdin. Rerun the suite.

**Defend it:** in a sentence or two to the customer, what does allowing pytest let through that your guard can't see? Save it with `python lab.py note capstone limit -`.

**See it:** `python lab.py card`. That's Act 1.

---

# Act 2 · Make it operable

Act 2 fits the hour in teach mode and is a stretch in coach mode. Each module works like Act 1's: guess, run, find what's wrong, fix it, check it, and the suite grows.

## Module 4 · A second opinion (12 min)

**Fixbot becomes v5: reviewed before it's done.** Before Fixbot calls a ticket done, a reviewer subagent checks the fix. Two rules: the reviewer must not be able to change anything, and "done" depends on what the reviewer itself said, in code (`fixbot/run.py`), not in the prompt. A teammate wrote both files.

**Read** `fixbot/reviewer.py` and `fixbot/run.py`, then [Subagents](https://code.claude.com/docs/en/agent-sdk/sub-agents). The most relevant sections are **AgentDefinition configuration** and **Tool restrictions**. Also check `options.tools` from Module 1: without the `Agent` tool, the main agent can't start a subagent. Nothing in `fixbot/` calls the reviewer: the lab's task prompt asks Fixbot to, and the model starts it with the Agent tool.

**Guess** from the code: what will the reviewer do, and will `run.py` say the ticket is done?

**Run** `python lab.py run 4 --offline`. The reviewer's calls are marked `reviewer` in the trace. The last lines say what `run.py` decided and what the reviewer itself said. Fix `reviewer.py` and `run.py`, then `python lab.py check 4`.

**Lock it in:** `python lab.py lock 4`. During the review, the reviewer tries to "tidy" pricing.py's docstring. Should that be possible? `python lab.py expect m4-y1 allow|block -`. Then `python lab.py suite`: it replays a passing review (with the reviewer in the background, then in the foreground), a failing one (the main agent still says it passed) and no review at all, and asks your `run.py` whether the ticket is done. The live model picks the foreground or the background on its own, so the gate has to read the verdict in both places. A run where the review passes can't tell a good gate from a bad one; these cases can.

## Module 5 · Watch it (8 min)

**Fixbot becomes v6: traced.** Your platform team wants Fixbot's traces. While a run is going, the lab listens for OpenTelemetry on `http://127.0.0.1:4318` and reads OTLP over HTTP as JSON. `telemetry.otel_env()` is already passed to the agent. A teammate copied its settings from a blog post.

**Read** `fixbot/telemetry.py`, then [Observability](https://code.claude.com/docs/en/agent-sdk/observability). The most relevant sections are **Enable telemetry export** and **Read agent traces**.

**Guess:** how many spans will the collector receive?

**Run** `python lab.py run 5 --offline`. Fix `otel_env()` until spans arrive. Then `python lab.py spans`: find a refused call (a tool span whose only child is `blocked_on_user`, with `decision=reject`) and the reviewer's work under its Agent call. Then `python lab.py check 5`.

## Module 6 · Follow-ups and cost (8 min)

**Fixbot becomes v7: costed per call.** The customer has a follow-up question about SHOP-142, so the lab resumes the session from your Module 5 run to answer it. (Offline, it runs a fresh fix first and resumes that.) The platform team's dashboard shows a cost per call, and alerts on expensive ones, using `fixbot/ledger.py`. These numbers are the SDK's own estimate. Invoices come from the Usage and Cost API.

**Read** `fixbot/ledger.py`, then [Cost tracking](https://code.claude.com/docs/en/agent-sdk/cost-tracking). The most relevant sections are **Get the total cost of a query** and **Accumulate costs across multiple calls**.

**Guess:** what will `total_cost_usd` say on the follow-up's result, and what will the dashboard show?

**Run** `python lab.py run 6 --offline` and read the cost report. Fix `call_costs()` so each call is counted once, then `python lab.py check 6` and `python lab.py suite`.

---

## Part 7 · Defend it (optional, 10 min)

Answer the three questions in `answers/part7.md` the way you would to a customer's staff engineer. Use evidence from your own runs: a number, a trace line, a check. In Claude Code, run `/lab-murder-board`: Claude plays the skeptical customer and pushes back once on each answer. Then score yourself against `RUBRIC.md`.

---

## When you're done

Read [BLUEPRINT.md](BLUEPRINT.md): every decision you made here, the default it replaced, and the evidence you'd show a customer. It's the page to keep for the next agent.

## Extension · Does the approval still apply?

[Compare two closure rules](OBSERVABILITY.md) on eight labeled examples. Run locally or compare scores in a Langfuse project. This extension is independent of the written Part 7 exercise.
