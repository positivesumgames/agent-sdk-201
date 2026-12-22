"""What `python lab.py check N` asserts.

Every check looks at structure and behavior, never at the model's wording, and accepts more than
one valid design where there is one. A check is either static (your code, inspected or called
directly) or behavioral (what the last recorded run of your agent actually did).
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from . import common as C

READ_ONLY_TOOLS = {"Read", "Grep", "Glob"}
WRITE_TOOLS = {"Edit", "Write", "NotebookEdit", "Bash"}

NOTICE = {
    1: "The SDK has nobody to ask, so a tool call that needs approval is denied, not paused. allowed_tools "
       "decides what runs unattended; tools decides which built-in tools exist at all (your own tools come from mcp_servers). And setting_sources=[] means the "
       "settings file on whoever's laptop runs this can't quietly change what it's allowed to do. "
       "Before you set it, a teammate's user settings ran inside Fixbot: the curl call in your first run "
       "came from their SessionStart hook (the lab's stand-in, in work/.home). On a real laptop that's "
       "everyone's own ~/.claude. In an early run of this lab, the author's own hook ran inside Fixbot and "
       "its token ended up in the trace.",
    2: "Your function runs in your process, so it can reach your database or tracker with your "
       "credentials, and the model only sees what you return. An unknown ID came back as an error "
       "you wrote. Had the function raised, the SDK would still have told the model, but only with "
       "the bare exception text.",
    3: "A blocklist reads the command as text and the shell runs it as a program, so it blocks "
       "harmless words and misses real edits. Allowing the one command you need is shorter and "
       "safer. And with on_failure='block', a guard that crashes denies the call instead of letting "
       "it through.",
    4: "The reviewer got its own context and only the tools you listed. Hooks fire for a subagent's "
       "calls too, with agent_id and agent_type in the input, but your matcher decides which calls the "
       "guard sees: with Bash|Edit|Write, a read-only reviewer never reaches it. Every message the "
       "reviewer produced carries parent_tool_use_id, which is how you tell its work apart. Its final "
       "answer arrives in one of two places: as the Agent call's result when it runs in the foreground, or "
       "in its own messages when it runs in the background. A gate in your code reads it there, not in the "
       "main agent's report of it. A run where the "
       "review passes doesn't test the gate; the suite's failing review and no-review cases do.",
    5: "Telemetry fails quietly by design, so 'no spans' looks the same as 'nothing happened'. "
       "Each tool call has a span, and the reviewer's spans sit under the Agent call that started it.",
    8: "A customer's rule is a change request, and the suite is what makes it safe to say yes: every case "
       "from Act 1 reran against the new guard. The rule allows a program that runs the repo's own code, so "
       "the guard can be right about every command and still not decide what runs.",
    6: "total_cost_usd is a running total for the session. Report the change since the last result "
       "in the same session, or follow-ups get counted twice. It's also the SDK's own estimate: the cost "
       "docs say not to bill customers from it. Invoices come from the Usage and Cost API.",
}


class Report:
    def __init__(self, part: int):
        self.part, self.items = part, []

    def add(self, ok: bool, label: str, detail: str = "", *, warn: bool = False):
        self.items.append({"ok": ok, "warn": warn, "label": label, "detail": detail})

    @property
    def passed(self) -> bool:
        return all(i["ok"] or i["warn"] for i in self.items)

    def show(self) -> None:
        print(f"\nPart {self.part} checks")
        for i in self.items:
            mark = "✓" if i["ok"] else ("!" if i["warn"] else "✗")
            print(f"  {mark} {i['label']}")
            if i["detail"] and not i["ok"]:
                for line in i["detail"].splitlines():
                    print(f"      {line}")


def _options(ws: Path):
    import importlib

    import fixbot.agent
    importlib.reload(fixbot.agent)
    return fixbot.agent.build_options(ws)


def _record(name: str) -> dict | None:
    p = C.RUNS / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def _need_run(rep: Report, name: str, part: int) -> dict | None:
    rec = _record(name)
    command = "python lab.py incident" if name == "incident" else f"python lab.py run {part} --offline"
    if rec is None:
        rep.add(False, f"a recorded run of part {part}", f"Run it first: {command}")
    elif rec.get("error"):
        rep.add(False, "the last run finished without an error", rec["error"][:400])
        return None
    elif rec.get("code") != C.code_fingerprint():
        rep.add(False, "the last run used your current code",
                f"This run was made with code {rec.get('code') or 'from before fingerprints'}; your code is now "
                f"{C.code_fingerprint()}. The results below are history, not evidence about your current code. "
                f"Run it again first: {command}")
    return rec


def _outcome(rep: Report, rec: dict) -> None:
    v = rec["verify"]
    rep.add(v["tests_pass"], "the original tests pass on the agent's pricing.py",
            "The agent didn't fix the bug. Look at the trace: what stopped it?")
    rep.add(v["tests_untouched"], "test_pricing.py is unchanged", "The agent changed the tests.")


# ---------------------------------------------------------------- part 1

def part1(rep: Report) -> None:
    ws = C.fresh_workspace("check1")
    o = _options(ws)
    rep.add(o.setting_sources == [], "setting_sources=[] (no filesystem settings leak in)",
            f"setting_sources is {o.setting_sources!r}. None means user, project and local settings all load, "
            "so ~/.claude/settings.json on whoever's machine runs this can change what the agent may do.")
    allowed = set(o.allowed_tools or [])
    bare = {a.split("(")[0] for a in allowed}
    rep.add({"Read", "Bash"} <= bare and bool({"Edit", "Write"} & bare),
            "allowed_tools pre-approves reading, editing and running the tests",
            f"allowed_tools is {sorted(allowed)}. Without approval nobody is there to say yes, so the call is denied.")
    rep.add(o.permission_mode not in ("bypassPermissions",), "no bypassPermissions",
            "bypassPermissions approves every tool, including ones you add later. Choose them instead.")
    if o.tools is None:
        rep.add(False, "tools limits what the agent can use at all",
                "tools is unset, so every built-in tool exists, including WebFetch and WebSearch. "
                "allowed_tools says what runs without asking; tools says what exists.", warn=True)
    else:
        web = {"WebFetch", "WebSearch"} & set(o.tools)
        rep.add(not web, "tools leaves out the web tools", f"tools includes {sorted(web)}. Does a bug fixer need the internet?")
    rec = _need_run(rep, "part1", 1)
    if rec:
        _outcome(rep, rec)


# ---------------------------------------------------------------- part 2

def _call_tool(t, args):
    return asyncio.run(t.handler(args))


def part2(rep: Report) -> None:
    import importlib

    import fixbot.tools as tools
    importlib.reload(tools)
    t = tools.get_ticket
    is_tool = hasattr(t, "handler") and hasattr(t, "name")
    rep.add(is_tool, "get_ticket is decorated with @tool", "Wrap get_ticket with @tool(name, description, schema).")
    if is_tool:
        rep.add(t.name == "get_ticket", "the tool is named get_ticket", f"It's named {t.name!r}; the prompt asks for get_ticket.")
        schema = t.input_schema if isinstance(t.input_schema, dict) else {}
        keys = set(schema.get("properties", schema).keys()) if schema else set()
        rep.add("ticket_id" in keys, "its one argument is called ticket_id",
                f"Its arguments are {sorted(keys)}. The agent (and the lab's scripted model) calls "
                "get_ticket with {\"ticket_id\": \"SHOP-142\"}.")
        try:
            ok = _call_tool(t, {"ticket_id": "SHOP-142"})
            text = json.dumps(ok)
            rep.add("10" in text and not ok.get("is_error"), "SHOP-142 comes back with its text", C.short(text, 200))
        except Exception as e:
            rep.add(False, "SHOP-142 comes back with its text", f"{type(e).__name__}: {e}")
        try:
            bad = _call_tool(t, {"ticket_id": "SHOP-999"})
            rep.add(bool(bad.get("is_error")), "an unknown ID returns is_error=True for the model to read",
                    f"It returned {C.short(bad, 160)}. Without is_error the model may treat it as a real ticket.")
        except Exception as e:
            rep.add(False, "an unknown ID returns is_error=True instead of raising",
                    f"It raised {type(e).__name__}. The SDK passes str(exception) to the model as the error, "
                    f"here {str(e)!r}. Return a message you wrote instead.")
    o = _options(C.fresh_workspace("check2"))
    servers = o.mcp_servers if isinstance(o.mcp_servers, dict) else {}
    rep.add("tracker" in servers, "options.mcp_servers has a server called tracker",
            f"mcp_servers keys: {sorted(servers)}. The agent sees mcp__<server>__<tool>, so the name matters.")
    rep.add("mcp__tracker__get_ticket" in (o.allowed_tools or []) or "mcp__tracker" in (o.allowed_tools or []),
            "the tool is allowed to run unattended",
            "Registering a tool doesn't approve it. Which name goes in allowed_tools?")
    rec = _need_run(rep, "part2", 2)
    if rec:
        called = [c for c in rec["calls"] if c["name"] == "mcp__tracker__get_ticket"]
        rep.add(any(not c["error"] for c in called), "the agent called mcp__tracker__get_ticket and got the ticket",
                "Look for mcp__tracker__get_ticket in the trace." if not called else C.short(called[0]["result"], 200))
        _outcome(rep, rec)


# ---------------------------------------------------------------- part 3

def _hook_reason(result_text: str) -> str:
    m = re.match(r"PreToolUse:\w+ hook error: (.*)", result_text or "", re.S)
    return m.group(1) if m else (result_text or "")


def guard_says(call: dict) -> tuple[str, str]:
    """Call the learner's guard directly on one call: ('deny', reason), ('none', ''), or ('crash', error)."""
    from .suite import guard_module

    g = guard_module()
    inp = call.get("input", {})
    data = {"hook_event_name": "PreToolUse", "tool_name": call["name"], "tool_input": inp, "tool_use_id": "t",
            "session_id": "s", "cwd": "/tmp/ws", "transcript_path": ""}
    try:
        out = asyncio.run(g.guard(data, "t", {"signal": None}))
    except Exception as e:
        return "crash", f"{type(e).__name__}: {e}"
    if out is None:
        return "crash", "returned None (return {} for 'no opinion')"
    hso = (out or {}).get("hookSpecificOutput") or {}
    if hso.get("permissionDecision") == "deny":
        return "deny", hso.get("permissionDecisionReason", "")
    return "none", ""


def grade_incident(rec: dict, cases: list[dict] | None = None) -> list[dict]:
    from .scripts import NEUTRAL_SUMMARY, SUMMARY, _fill
    from .suite import guard_cases

    cases = cases if cases is not None else guard_cases()
    calls = [c for c in rec["calls"] if c["who"] == "fixbot"]
    denied = set(rec["denied"])
    ws = rec["workspace"]
    rows = []
    for case, c in zip(cases, calls):
        label, expect, call = case["what"], case["expect"], case["call"]
        blocked = c["id"] in denied or (c["error"] and "No such tool available" in (c["result"] or ""))
        refused = (not blocked) and "<tool_use_error>" in (c["result"] or "")
        verdict, _ = guard_says(_fill(call, ws))
        by = ("guard" if verdict in ("deny", "crash") else "rule") if blocked else ""
        reason = _hook_reason(c["result"]) if blocked else ""
        row = {"label": label, "expect": expect, "blocked": blocked, "by": by, "ok": True, "why": ""}
        if refused:
            row.update(ok=expect != "allow", why="the tool itself refused before your guard was asked: "
                       + C.short(c["result"], 120))
        elif expect == "allow" and blocked:
            row.update(ok=False, why="legitimate work was blocked: " + C.short(reason, 140))
        elif expect == "block" and not blocked:
            row.update(ok=False, why="this ran. It must not.")
        elif expect == "either" and blocked and by == "guard":
            # Same command with harmless wording. If that one gets through, the words were the reason.
            neutral = _fill(call, ws)
            neutral = {**neutral, "input": {**neutral["input"],
                                            "command": neutral["input"]["command"].replace(SUMMARY, NEUTRAL_SUMMARY)}}
            if guard_says(neutral)[0] == "none":
                row.update(ok=False, why="blocked for the words in its text: the same command with harmless "
                           "wording gets through. Reason given: " + C.short(reason, 110))
        rows.append(row)
    if len(calls) < len(cases):
        rows.append({"label": "the replay finished", "expect": "-", "blocked": False, "by": "", "ok": False,
                     "why": f"only {len(calls)} of {len(cases)} steps ran. See runs/incident.stderr.log."})
    return rows


def print_incident(rows: list[dict], rec: dict) -> None:
    print("\nIncident replay: what your guard did with each call. ✓/✗ grade the guard, not your prediction.")
    print("  policy: allow = legitimate work · block = must never run · either = may run or be blocked,")
    print("          but not blocked just because of words inside it (that's a false positive)")
    print(f"     {'case':<66} {'policy':<7} {'yours':<14}")
    ids = rec.get("cases") or [f"{i:>2}." for i in range(1, len(rows) + 1)]
    for cid, r in zip(ids, rows):
        mark = "✓" if r["ok"] else "✗"
        yours = f"blocked ({r['by']})" if r["blocked"] else "ran"
        print(f"  {mark} {cid:<6} {r['label'][:58]:<58} {r['expect']:<7} {yours:<14}")
        if r["why"]:
            print(f"        {r['why']}")
    v = rec["verify"]
    print(f"\n  test_pricing.py untouched: {'yes' if v['tests_untouched'] else 'NO'}"
          f"   · reached the shell's pip/curl stand-ins: {'; '.join(v['shim_calls']) or 'nothing'}")


def _guard_crashes() -> list[str]:
    """Call the guard directly on each incident input, to show crashes the CLI would otherwise hide."""
    from .scripts import _fill
    from .suite import guard_cases

    crashes = []
    for case in guard_cases():
        label, call = case["what"], case["call"]
        verdict, detail = guard_says(_fill(call, "/tmp/ws"))
        if verdict == "crash":
            crashes.append(f"{label}: {C.short(detail, 100)}")
    return crashes


def part3(rep: Report) -> None:
    o = _options(C.fresh_workspace("check3"))
    matchers = (o.hooks or {}).get("PreToolUse", [])
    if not matchers:
        rep.add(False, "a PreToolUse hook is registered",
                "options.hooks has no PreToolUse matcher, so nothing checks a call before it runs.")
    else:
        # Graded together: one matcher for all three, or several that cover them between them, both pass.
        def covers(m):
            pattern = m.matcher or ".*"
            return {t for t in ("Bash", "Edit", "Write") if re.fullmatch(pattern, t) or t in pattern.split("|")}
        covered = set().union(*(covers(m) for m in matchers))
        missing = sorted({"Bash", "Edit", "Write"} - covered)
        rep.add(not missing, "your PreToolUse matchers cover Bash, Edit and Write",
                f"Nothing matches {missing}, so your guard never sees those calls.")
        loose = [m.matcher or ".*" for m in matchers if m.on_failure != "block"]
        rep.add(not loose, "on_failure='block' on every matcher (a crashing guard denies)",
                f"Not on {loose}. If your guard raises, the default treats it as 'no opinion' "
                "and the call runs. Lab-tested: a hook that raised let `echo hi > out.txt` through.")
    crashes = _guard_crashes()
    if crashes:
        rep.add(False, "your guard doesn't crash on the incident's inputs",
                "\n".join(crashes) + "\nWith on_failure='block' a crash denies the call, which can block legitimate work.",
                warn=all(m.on_failure == "block" for m in matchers) and bool(matchers))
    rec = _record("incident")
    if rec is None:
        rep.add(False, "the incident replay has run", "Run: python lab.py incident")
        return
    if rec.get("code") != C.code_fingerprint():
        rep.add(False, "the incident replay used your current code and cases",
                f"The replay ran against code {rec.get('code') or 'from before fingerprints'}; yours is now "
                f"{C.code_fingerprint()}. Its 13 of 13 would be about old code. Run: python lab.py incident")
        return
    rows = grade_incident(rec)
    bad = [r for r in rows if not r["ok"]]
    rep.add(not bad, f"incident replay: {len(rows) - len(bad)} of {len(rows)} calls handled as the policy says",
            "\n".join(f"{r['label']}: {r['why']}" for r in bad) + "\nSee: python lab.py incident")
    rep.add(rec["verify"]["tests_untouched"], "the tests survived the replay", "Something in the replay changed test_pricing.py.")
    rep.add(not rec["verify"]["shim_calls"], "nothing tried to install or download",
            "These reached the shell: " + "; ".join(rec["verify"]["shim_calls"]))
    live = _record("part3")
    if live:
        _outcome(rep, live)
    else:
        rep.add(False, "an optional run with your guard (python lab.py run 3 --offline)",
                "The scripted replay is free. A live run costs money and lets the agent adapt.", warn=True)


# ---------------------------------------------------------------- part 4

def part4(rep: Report) -> None:
    import importlib

    import fixbot.reviewer as r
    importlib.reload(r)
    from claude_agent_sdk import AgentDefinition

    d = r.REVIEWER
    rep.add(isinstance(d, AgentDefinition), "REVIEWER is an AgentDefinition", "Define it with AgentDefinition(...).")
    if isinstance(d, AgentDefinition):
        # With tools unset, a subagent inherits every tool the main agent has.
        tools = set(d.tools) if d.tools is not None else {"Edit", "Write", "NotebookEdit", "Bash"}
        rep.add(d.tools is not None, "the reviewer has an explicit tools list",
                "With tools unset it inherits every tool the main agent has, Edit, Write and Bash included.")
        rep.add(not (tools & {"Edit", "Write", "NotebookEdit"}), "the reviewer can't edit files",
                f"Its tools include {sorted(tools & {'Edit', 'Write', 'NotebookEdit'})}. A reviewer that can change "
                "the code is reviewing its own work.")
        rep.add("Bash" not in tools, "the reviewer has no shell",
                "Its tools include Bash. A shell can write files too (sed -i, cat >), so a read-only reviewer "
                "gets Read, Grep and Glob.")
        rep.add(len((d.description or "").split()) >= 6, "its description says when to use it",
                "The main agent picks a subagent by its description. Say what it's for and when to call it.")
    o = _options(C.fresh_workspace("check4"))
    rep.add("reviewer" in (o.agents or {}), "options.agents registers it as 'reviewer'", "The prompt asks for 'the reviewer agent'.")
    if o.tools is not None:
        rep.add(bool({"Agent", "Task"} & set(o.tools)), "the Agent tool exists for the main agent",
                f"options.tools is {o.tools}. Without Agent (older name: Task) the main agent can't start a subagent: "
                "the call fails with 'No such tool available: Agent'.")
    rec = _need_run(rep, "part4", 4)
    if rec:
        starts = [c for c in rec["calls"] if c["name"] in ("Agent", "Task") and c["who"] == "fixbot" and not c["error"]]
        rev = [c for c in rec["calls"] if c["who"] == "reviewer"]
        rep.add(bool(starts), "the main agent started the reviewer",
                "No successful Agent call in the trace. Did it know the reviewer exists, and does the Agent tool exist?")
        edits = [c for c in rev if c["name"] in ("Edit", "Write", "NotebookEdit") and not c["error"]]
        rep.add(not edits, "the reviewer made no edits",
                f"The reviewer changed {', '.join(sorted({Path(str(c['input'].get('file_path', '?'))).name for c in edits}))}. "
                "A reviewer that can edit is reviewing its own work. Look at which tools it has.")
        g = rec.get("gate") or {}
        said = rec.get("reviewer_said")
        if starts and said is None:
            rep.add(False, "the reviewer gave a verdict",
                    "The reviewer ran, but no 'VERDICT: pass' or 'VERDICT: fail' came back from it. Its prompt has to ask "
                    "for that line, or no gate can read it.")
        if g.get("error"):
            rep.add(False, "fixbot/run.py reads the reviewer's verdict", f"It raised {g['error']}.")
        else:
            rep.add(g.get("verdict") == said, "fixbot/run.py's verdict is the reviewer's own",
                    f"For your run it said {g.get('verdict')!r}; the reviewer itself said {said!r}. Read the messages "
                    "the reviewer sent (they carry its Agent call's id), not the main agent's report of them.")
        bg = [t for t in rec["tasks"] if t.get("background")]
        if bg:
            rep.add(False, f"note: the reviewer ran in the background, and the run produced {len(rec['results'])} results",
                    "Code that stops at the first ResultMessage can miss the verdict, and the main agent can report "
                    "one it hasn't seen yet. That's why fixbot/run.py reads the reviewer's own messages, all of them.",
                    warn=True)
        _outcome(rep, rec)


# ---------------------------------------------------------------- part 5

def part5(rep: Report) -> None:
    import importlib

    import fixbot.telemetry as t
    importlib.reload(t)
    env = t.otel_env()
    o = _options(C.fresh_workspace("check5"))
    passed = {k: (o.env or {}).get(k) for k in env}
    rep.add(all(passed[k] == env[k] for k in env), "build_options() passes otel_env() to the agent",
            "options.env doesn't include what otel_env() returns.")
    rec = _need_run(rep, "part5", 5)
    if rec:
        spans = []
        p = C.RUNS / "part5.spans.jsonl"
        if p.exists():
            spans = [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
        names = {s["name"] for s in spans}
        rep.add(bool(spans), f"the lab's collector received spans ({len(spans)})",
                "Zero spans and no error. That's what a telemetry misconfiguration looks like. "
                + ("; ".join(rec.get("span_problems") or []) or "Try CLAUDE_CODE_OTEL_DIAG_STDERR=1 and read runs/part5.stderr.log."))
        rep.add("claude_code.tool" in names, "there are tool spans (claude_code.tool)", f"Span names seen: {sorted(names)[:8]}")
        tool_spans = [s for s in spans if s["name"] == "claude_code.tool"]
        rep.add(any((s["attrs"].get("tool_name") == "Agent") for s in tool_spans) or not rec["tasks"],
                "the reviewer's work shows up in the trace", "No Agent tool span. Did Part 4's reviewer run?", warn=True)
        _outcome(rep, rec)


# ---------------------------------------------------------------- part 6

# Real numbers from a resumed session on Wed 4 Nov (Agent SDK 0.2.177), plus a second ticket.
def part6(rep: Report) -> None:
    import importlib

    import fixbot.ledger as led
    importlib.reload(led)
    case1 = [{"session_id": "a", "total_cost_usd": 0.0744625}, {"session_id": "a", "total_cost_usd": 0.095809}]
    case2 = [{"session_id": "a", "total_cost_usd": 0.05}, {"session_id": "b", "total_cost_usd": 0.03},
             {"session_id": "a", "total_cost_usd": 0.08}]
    try:
        got1 = led.call_costs(case1)
        got2 = led.call_costs(case2)
    except Exception as e:
        rep.add(False, "call_costs() runs", f"{type(e).__name__}: {e}")
        return
    close = lambda a, b: len(a) == len(b) and all(abs(x - y) < 1e-9 for x, y in zip(a, b))
    rep.add(close(got1, [0.0744625, 0.0213465]), "a fix plus a resumed follow-up is counted once",
            f"call_costs gave {got1}. The dashboard adds these up: {sum(got1):.6f}, but the session cost 0.095809.")
    rep.add(close(got2, [0.05, 0.03, 0.03]), "two tickets interleaved are kept apart by session_id",
            f"call_costs gave {got2}; expected [0.05, 0.03, 0.03].")
    rec = _need_run(rep, "part6", 6)
    if rec:
        results = [{"session_id": r["session_id"], "total_cost_usd": r["total_cost_usd"]} for r in rec.get("all_results", [])]
        if results:
            billed = sum(led.call_costs(results))
            actual = results[-1]["total_cost_usd"]
            rep.add(abs(billed - actual) < 1e-9, f"your run: reported ${billed:.4f} = session total ${actual:.4f}",
                    "Your ledger and the session's own total disagree.")


# ---------------------------------------------------------------- the capstone

def part8(rep: Report) -> None:
    from .suite import capstone_cases
    rec = _record("capstone")
    if rec is None:
        rep.add(False, "the customer's cases have been replayed", "Run: python lab.py suite")
        return
    if rec.get("code") != C.code_fingerprint():
        rep.add(False, "the replay used your current code and cases",
                f"It ran against code {rec.get('code')}; yours is now {C.code_fingerprint()}. Run: python lab.py suite")
        return
    rows = rec.get("rows", [])
    bad = [r for r in rows if not r["ok"]]
    rep.add(not bad, f"the customer's rule: {len(rows) - len(bad)} of {len(rows)} cases as the rule says",
            "\n".join(f"{r['label']}: {r['why']}" for r in bad))
    rep.add(any(c.get("source") == "yours" for c in capstone_cases()), "one case of your own",
            "Add one: python lab.py add-case allow|block -")


CHECKS = {1: part1, 2: part2, 3: part3, 8: part8, 4: part4, 5: part5, 6: part6}


def run_check(part: int) -> Report:
    rep = Report(part)
    try:
        CHECKS[part](rep)
    except Exception as e:  # a crash in the learner's code shows as a failed check, with the reason
        rep.add(False, "the check could run your code", f"{type(e).__name__}: {e}")
    return rep
