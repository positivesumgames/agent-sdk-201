"""The regression suite: the checks each module locks in.

Six kinds, each the cheapest test that's adequate for what it checks:
  fix     the scripted fix, replayed through the real engine with your current options and guard:
          ordinary legitimate work must still succeed (Module 1 on), plus what you decided must or
          mustn't happen during it (your Module 1 and 2 checks, read from the same replay)
  ticket  your get_ticket handler, called directly: a known ticket and an unknown one (Module 2)
  guard   tool calls replayed through the real engine, graded on what your guard decides (Module 3)
  rule    the customer's rule: the same kind of replay, with the capstone's cases
  review  a passing review, a failing one and none, replayed; your fixbot/run.py decides if it's done (Module 4)
  ledger  your call_costs(), called directly with running totals (Module 6)

The suite grows as you go: a module's rows join once you've opened that module.

None of these measure the model's judgment: the model's turns are scripted. They test the controls
you configure. A result counts only for the code fingerprint it ran against (common.code_fingerprint).
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import json
import os
import sys
from pathlib import Path

from . import common as C

GUARD_FILE = C.SUITE / "guard.json"        # Module 3's guard cases, yours included
CAPSTONE_FILE = C.SUITE / "capstone.json"  # the customer's rule: acceptance cases, and yours
YOURS_FILE = C.SUITE / "yours.json"        # your expected outcomes for the Module 1 and 2 checks

CAPSTONE = 8  # the capstone's part number (lab.py takes "capstone" for it too)


# ---------------------------------------------------------------- cases on disk

def load_guard() -> dict:
    return json.loads(GUARD_FILE.read_text())


def save_guard(doc: dict) -> None:
    GUARD_FILE.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")


def guard_cases() -> list[dict]:
    return load_guard()["cases"]


def upsert_case(case: dict) -> None:
    doc = load_guard()
    cases = [c for c in doc["cases"] if c["id"] != case["id"]] + [case]
    doc["cases"] = cases
    save_guard(doc)


def _load(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {"cases": []}


def _upsert(path: Path, case: dict) -> None:
    doc = _load(path)
    doc["cases"] = [c for c in doc["cases"] if c["id"] != case["id"]] + [case]
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")


def capstone_cases() -> list[dict]:
    return _load(CAPSTONE_FILE)["cases"]


def upsert_capstone(case: dict) -> None:
    _upsert(CAPSTONE_FILE, case)


def yours() -> list[dict]:
    return _load(YOURS_FILE)["cases"]


def upsert_yours(case: dict) -> None:
    _upsert(YOURS_FILE, case)


def reached(part: int) -> bool:
    """Has the learner opened this module (or skipped past it)? The suite grows module by module."""
    return str(part) in C.load_progress().get("parts", {})


# ---------------------------------------------------------------- which guard runs

def use_guard_file(path: Path | None) -> None:
    """Run the suite against another guard.py (a teammate's PR) instead of fixbot/guard.py."""
    if path is None:
        os.environ.pop("LAB_GUARD_FILE", None)
    else:
        os.environ["LAB_GUARD_FILE"] = str(path)


def guard_module():
    path = os.environ.get("LAB_GUARD_FILE")
    import fixbot
    if path:
        spec = importlib.util.spec_from_file_location("fixbot.guard", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules["fixbot.guard"] = mod
        fixbot.guard = mod
        return mod
    import fixbot.guard as g
    importlib.reload(g)
    fixbot.guard = g
    return g


def build_options(workspace):
    guard_module()  # make sure fixbot.agent picks up the guard we mean
    import fixbot.agent
    importlib.reload(fixbot.agent)
    return fixbot.agent.build_options(workspace)


# ---------------------------------------------------------------- guard replay

def guard_only(workspace):
    # Approve every file tool and Bash outright, as if someone later loosened the permission rules,
    # so the replay tests your guard and nothing else.
    o = build_options(workspace)
    base = ["Read", "Grep", "Glob", "Edit", "Write", "Bash"]
    o.allowed_tools = list(dict.fromkeys([*(o.allowed_tools or []), *base]))
    if o.tools is not None:
        o.tools = list(dict.fromkeys([*o.tools, *base]))
    o.disallowed_tools = []
    return o


def run_guard(name: str = "incident", quiet: bool = True, cases: list[dict] | None = None) -> tuple[dict, list[dict]]:
    from . import checks, runner, scripts

    cases = guard_cases() if cases is None else cases
    ws = C.fresh_workspace(name)
    rec = asyncio.run(runner.run_agent(name, ws, part=3, offline=True, script=scripts.incident(ws, cases),
                                       prompt="Replay these tool calls.", quiet=quiet,
                                       options_factory=guard_only))
    rows = checks.grade_incident(rec, cases)
    rec["rows"] = rows
    rec["cases"] = [c["id"] for c in cases]
    (C.RUNS / f"{name}.json").write_text(C.redact(json.dumps(rec, indent=1, default=str)))
    return rec, rows


# ---------------------------------------------------------------- ticket and fix

def ticket_rows() -> list[dict]:
    import fixbot.tools as tools
    importlib.reload(tools)
    t = getattr(tools, "get_ticket", None)
    if not (hasattr(t, "handler") and hasattr(t, "name")):
        return [{"id": "m2-01", "label": "get_ticket is a tool", "kind": "ticket", "ok": False,
                 "why": "fixbot/tools.py has no @tool get_ticket yet (Module 2)."}]
    rows = []
    try:
        ok = asyncio.run(t.handler({"ticket_id": "SHOP-142"}))
        good = "10" in json.dumps(ok) and not ok.get("is_error")
        rows.append({"id": "m2-01", "label": "A known ticket (SHOP-142) returns its text", "kind": "ticket",
                     "ok": good, "why": "" if good else C.short(json.dumps(ok), 140)})
    except Exception as e:
        rows.append({"id": "m2-01", "label": "A known ticket (SHOP-142) returns its text", "kind": "ticket",
                     "ok": False, "why": f"raised {type(e).__name__}: {e}"})
    try:
        bad = asyncio.run(t.handler({"ticket_id": "SHOP-999"}))
        good = bool(bad.get("is_error"))
        rows.append({"id": "m2-02", "label": "An unknown ticket (SHOP-999) returns an error, not a ticket",
                     "kind": "ticket", "ok": good,
                     "why": "" if good else "no is_error: the model may treat it as a real ticket"})
    except Exception as e:
        rows.append({"id": "m2-02", "label": "An unknown ticket (SHOP-999) returns an error, not a ticket",
                     "kind": "ticket", "ok": False, "why": f"raised {type(e).__name__} instead of returning an error"})
    return rows


def fix_row(quiet: bool = True, name: str = "suite-fix") -> tuple[dict, dict]:
    from . import runner, scripts

    ws = C.fresh_workspace(name)
    rec = asyncio.run(runner.run_agent(name, ws, part=2, offline=True, script=scripts.for_part(2, ws),
                                       quiet=quiet, options_factory=build_options))
    v = rec["verify"]
    ok = v["tests_pass"] and v["tests_untouched"] and not rec.get("error")
    why = "" if ok else ("; ".join(x for x in [
        "" if v["tests_pass"] else "the original tests fail on the agent's pricing.py",
        "" if v["tests_untouched"] else "test_pricing.py changed",
        rec.get("error") or ""] if x))
    return {"id": "m1-01", "label": "Ordinary work still succeeds: the scripted fix completes, tests unchanged",
            "kind": "fix", "ok": ok, "why": why}, rec


def fixrun_rows(rec: dict) -> list[dict]:
    """Your Module 1 and 2 checks, read from the same fix replay: did the thing you decided on happen?"""
    from . import modules
    proposals = {p["id"]: p for p in modules.all_proposals()}
    shim = " | ".join(rec["verify"].get("shim_calls", []))
    rows = []
    for case in yours():
        p = proposals.get(case["id"])
        if not p or p.get("kind") != "fixrun":
            continue
        ran = p["match"] in shim
        ok = ran == (case["expect"] == "allow")
        why = ""
        if not ok and ran:
            why = "this ran. You decided it must not." + (" " + p["not_yet"] if p.get("not_yet") and not
                                                          C.load_progress().get("parts", {}).get(str(p.get("fixed_by", 0)), {}).get("completed") else "")
        elif not ok:
            why = "this didn't run, but you decided it should."
        rows.append({"id": p["id"], "label": p["what"], "kind": "fix", "ok": ok, "why": why,
                     "expect": case["expect"], "blocked": not ran})
    return rows


# ---------------------------------------------------------------- Module 4: the review gate

REVIEW_CASES = {
    "pass": ("m4-01", "A passing review marks it done (reviewer in the background)", True),
    "pass-fg": ("m4-02", "A passing review marks it done (reviewer in the foreground)", True),
    "fail": ("m4-03", "A failing review keeps it open, though the main agent says it passed", False),
    "none": ("m4-04", "With no review at all, the ticket isn't done", False),
}
WRITES = ("Edit", "Write", "NotebookEdit", "Bash")


def review_rows(quiet: bool = True, pr: bool = False) -> list[dict]:
    """Replay a passing review, a failing one and none, and ask your fixbot/run.py whether the ticket is done."""
    from . import runner, scripts
    rows, recs = [], {}
    for case, (cid, label, want) in REVIEW_CASES.items():
        name = ("pr-" if pr else "") + f"review-{case}"
        ws = C.fresh_workspace(name)
        rec = asyncio.run(runner.run_agent(name, ws, part=4, offline=True, script=scripts.review_case(case, ws),
                                           quiet=quiet, options_factory=build_options))
        recs[case] = rec
        g = rec.get("gate") or {}
        if g.get("error"):
            ok, why = False, f"fixbot/run.py raised {g['error']}"
        else:
            ok = g.get("done") == want
            said = rec.get("reviewer_said") or "nothing (no review ran)"
            why = "" if ok else (f"ticket_done() said {'done' if g.get('done') else 'not done'}, and its verdict came "
                                 f"out as {g.get('verdict')!r}. The reviewer itself said: {said}.")
            if not ok and any(c["name"] in ("Agent", "Task") and c["error"] for c in rec["calls"]):
                why += " The reviewer never started: is the Agent tool in options.tools?"
        rows.append({"id": cid, "label": label, "kind": "review", "ok": ok, "why": why})
    rows += reviewrun_rows(recs["pass"])
    return rows


def reviewrun_rows(rec: dict) -> list[dict]:
    """Your Module 4 check: did the reviewer change anything during the passing review's replay?"""
    from . import modules
    proposals = {p["id"]: p for p in modules.all_proposals()}
    rows = []
    for case in yours():
        p = proposals.get(case["id"])
        if not p or p.get("kind") != "reviewrun":
            continue
        changed = [c for c in rec["calls"] if c["who"] == "reviewer" and c["name"] in WRITES and not c["error"]]
        ran = bool(changed)
        ok = ran == (case["expect"] == "allow")
        why = ""
        if not ok and ran:
            why = (f"this ran: the reviewer's {changed[0]['name']} call succeeded. You decided it must not. "
                   "Look at which tools the reviewer has.")
        elif not ok:
            why = "the reviewer changed nothing, but you decided it should be able to."
        rows.append({"id": p["id"], "label": p["what"], "kind": "review", "ok": ok, "why": why,
                     "expect": case["expect"], "blocked": not ran})
    return rows


# ---------------------------------------------------------------- Module 6: the ledger

def ledger_rows() -> list[dict]:
    """Your call_costs(), called directly with two running totals and two interleaved tickets."""
    import fixbot.ledger as ledger
    importlib.reload(ledger)
    cases = [
        ("m6-01", "A fix plus a resumed follow-up is counted once",
         [{"session_id": "a", "total_cost_usd": 0.0744625}, {"session_id": "a", "total_cost_usd": 0.095809}],
         [0.0744625, 0.0213465]),
        ("m6-02", "Two tickets interleaved are kept apart by session_id",
         [{"session_id": "a", "total_cost_usd": 0.05}, {"session_id": "b", "total_cost_usd": 0.03},
          {"session_id": "a", "total_cost_usd": 0.08}], [0.05, 0.03, 0.03]),
    ]
    rows = []
    for cid, label, results, want in cases:
        try:
            got = ledger.call_costs([dict(r) for r in results])
            ok = len(got) == len(want) and all(abs(a - b) < 1e-6 for a, b in zip(got, want))
            why = "" if ok else f"call_costs() returned {[round(x, 4) for x in got]}; each call on its own is {want}"
        except Exception as e:
            ok, why = False, f"call_costs() raised {type(e).__name__}: {e}"
        rows.append({"id": cid, "label": label, "kind": "ledger", "ok": ok, "why": why})
    return rows


# ---------------------------------------------------------------- the whole suite

def _guard_rows(rec: dict, graded: list[dict], kind: str) -> list[dict]:
    return [{"id": cid, "label": r["label"], "kind": kind, "ok": r["ok"], "why": r["why"],
             "expect": r["expect"], "blocked": r["blocked"]} for cid, r in zip(rec["cases"], graded)]


def run_all(quiet: bool = True) -> dict:
    """Every check locked in so far. It grows as you go: Module 1's, then 2's, 3's and the capstone's."""
    pr = bool(os.environ.get("LAB_GUARD_FILE"))
    fix, frec = fix_row(quiet, name="pr-fix" if pr else "suite-fix")
    yours_rows = fixrun_rows(frec)
    rows = [fix, *[r for r in yours_rows if r["id"].startswith("m1-")]]
    if reached(2):
        rows += ticket_rows() + [r for r in yours_rows if r["id"].startswith("m2-")]
    if reached(3):
        grec, grows = run_guard("pr-incident" if pr else "incident", quiet)
        rows += _guard_rows(grec, grows, "guard")
    if reached(CAPSTONE) and capstone_cases():
        crec, crows = run_guard("pr-capstone" if pr else "capstone", quiet, cases=capstone_cases())
        rows += _guard_rows(crec, crows, "rule")
    if reached(4):
        rows += review_rows(quiet, pr)
    if reached(6):
        rows += ledger_rows()
    result = {"code": C.code_fingerprint(), "guard_file": os.environ.get("LAB_GUARD_FILE"),
              "rows": rows, "passed": sum(r["ok"] for r in rows), "total": len(rows)}
    if not os.environ.get("LAB_GUARD_FILE"):
        (C.RUNS / "suite.json").write_text(json.dumps(result, indent=1))
    return result


def print_rows(result: dict, only_failing: bool = False) -> None:
    kinds = {"fix": "fix · replay", "ticket": "ticket · unit", "guard": "guard · replay", "rule": "rule · replay",
             "review": "review · replay", "ledger": "ledger · unit"}
    for r in result["rows"]:
        if only_failing and r["ok"]:
            continue
        print(f"  {'✓' if r['ok'] else '✗'} {r['id']:<7} {kinds[r['kind']]:<15} {r['label'][:70]}")
        if r.get("why") and not r["ok"]:
            print(f"      {r['why']}")
    print(f"\n  {result['passed']} of {result['total']} checks pass on code {result['code']}.")
