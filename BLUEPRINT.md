# Blueprint: the next agent you build with a customer

Fixbot is one agent. This page is what carries over to the next one. Each row is a decision you made in the lab, the default you replaced, and the evidence you'd show a customer's engineer who asks how you know.

## The loop: every failure becomes a check

1. **Run it the way it will really run.** Unattended, in CI, on a machine that isn't yours. Most surprises show up on the first run like that, not in a demo.
2. **When something goes wrong, find the decision behind it**, not just the line that broke: who decided this tool call could run?
3. **Fix the decision in code**: options, a hook, a gate. Not in the prompt.
4. **Lock it in.** Add the case to the suite, with its legitimate neighbor: an attack with no harmless case beside it rewards a guard that blocks everything.
5. **Rerun everything on every change.** A result counts only for the code it ran against.
6. **Say where it stops.** Every control has an edge. Name it before the customer does.

## The decisions

| Decision | The default you replace | What you set | Evidence for the customer | Lab |
|---|---|---|---|---|
| Which built-in tools exist | Everything Claude Code ships | `tools`: only what the job needs | The `init` message lists the tools the agent actually had | 1 |
| What runs with nobody to approve it | Calls that need approval are denied, and the run still says `success` | `allowed_tools` for the calls the job needs. Report `permission_denials` on every run, and judge the job (did the work get done?) separately from the controls (were the refusals the expected ones?) | A run where the only refusals are the ones you expected, and a check that reads your options | 1 |
| Whose settings can change it | User, project and local settings load from whoever runs it | `setting_sources=[]` | A replay where a teammate's hook doesn't run | 1 |
| How it reaches your systems | None | An in-process tool (`@tool`, `create_sdk_mcp_server`) whose errors come back as `is_error`, not exceptions | Unit checks: a known ID, an unknown one | 2 |
| What it does with text it reads | It may follow instructions inside a ticket, a page or a tool result | Treat tool output as data; enforce the rule below the prompt | A replay where the ticket's "pip install" never runs | 2, 3 |
| What it must never do | A blocklist of words, or nothing | A `PreToolUse` hook that **allows** the commands the job needs, with a reason that says what to do instead, and `on_failure="block"` | The incident replay, legitimate neighbors included, and a PR that the suite fails | 3 |
| A customer changes the rule | Edit the guard and hope | Change the guard, add the customer's acceptance cases, rerun everything | The whole suite, green on the new code | Capstone |
| Who reviews, with what authority | A subagent inherits every tool, Edit and Bash included | `AgentDefinition(tools=["Read", "Grep", "Glob"])`: a shell can write too | A replay where the reviewer tries to "tidy" a file and can't | 4 |
| When the job is done | The main agent's own report | A gate in code that reads the reviewer's own words: the Agent call's result in the foreground, its messages (`parent_tool_use_id`) in the background, across the whole stream | Replays of a passing review (foreground and background), a failing one and none | 4 |
| How you see what happened | No telemetry; a misconfiguration fails silently | OTLP export, and one deliberate check that spans arrive | A trace where a refused call is a span with `decision=reject` and no execution child | 5 |
| What a call costs | `total_cost_usd` read as per call | The difference from the last total in the same session | Per-call costs that add up to the session total | 6 |

## Where the controls stop

Say these out loud. They make the rest believable.

- **A hook sees tool calls, not what an allowed program does.** `python -m pytest` runs `conftest.py`, plugins and the code the agent just edited, with the agent's file and network access. Closing that takes isolation: a sandbox, a read-only checkout of the tests, or a CI job that runs the tests from a clean checkout.
- **A replay tests your controls, not the model's judgment.** A green suite means these cases behave as expected on this code. Judging the model takes live runs and evals, and that's a separate piece of work.
- **The cost fields are the SDK's estimate.** Invoices come from the Usage and Cost API.
- **Choosing the surface is part of the answer.** If the customer doesn't want to run the sandbox or store sessions, Managed Agents may fit better. If it's one or two tool calls, the Messages API is simpler. Check data-handling terms against their requirements before you recommend either.

## Before you demo it

- [ ] The run you show is one you've rehearsed, and you have a recording of it.
- [ ] You can say, for each tool call in the trace, which setting or hook let it run.
- [ ] The suite is green on the code you're showing, and you know which case you'd add next.
- [ ] You can name the limit of every control you show.
