#!/usr/bin/env python3
"""Agent SDK 201 lab runner. Run `python lab.py` for the list of commands."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from _lab import common as C  # noqa: E402  (stdlib only, so `statusline` works on any python3)

# In the order they're done. The capstone is part 8 (lab.py also takes "capstone"); it closes Act 1.
PARTS = {
    1: ("Let it act", "fixbot/agent.py"),
    2: ("Give it the ticket", "fixbot/tools.py"),
    3: ("Guard it", "fixbot/guard.py"),
    8: ("The customer's rule", "fixbot/guard.py"),
    4: ("A second opinion", "fixbot/reviewer.py"),
    5: ("Watch it", "fixbot/telemetry.py"),
    6: ("Follow-ups and cost", "fixbot/ledger.py"),
    7: ("Defend it (optional)", "answers/part7.md"),
}
ORDER = list(PARTS)
CAPSTONE = 8


def part_arg(text: str) -> int:
    """A module number, or "capstone"."""
    if text.strip().lower() in ("capstone", "cap", "c"):
        return CAPSTONE
    n = int(text)
    if n not in PARTS:
        raise argparse.ArgumentTypeError(f"no module {n}: use 1 to 7, or capstone")
    return n


def label(part: int) -> str:
    return "capstone" if part == CAPSTONE else f"module {part}"


def the(part: int) -> str:
    return "the capstone" if part == CAPSTONE else f"module {part}"


# ---------------------------------------------------------------- predictions

def prediction(part: int) -> str:
    p = C.ANSWERS / f"part{part}.md"
    if not p.exists():
        return ""
    text = p.read_text()
    # Every "## Predict" section counts, so a pasted second heading doesn't hide the prediction.
    blocks = re.findall(r"^## Predict.*?\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    body = " ".join(re.sub(r"<!--.*?-->", "", b, flags=re.S).strip() for b in blocks).strip()
    return body if len(body.split()) >= 3 else ""


SECTIONS = {"predict": "## Predict", "wrong": "## What went wrong", "limit": "## What a pass doesn't prove"}


def cmd_note(args) -> None:
    """Save the learner's own words, exactly as given, under a heading in answers/partN.md."""
    heading = SECTIONS[args.section]
    text = C.learner_text(args.text)
    if len(text.split()) < 3:
        sys.exit("That's very short. A sentence is enough, in the learner's own words.")
    p = C.ANSWERS / f"part{args.part}.md"
    body = p.read_text() if p.exists() else f"# Part {args.part}\n\n## Predict\n"
    m = re.search(rf"^{re.escape(heading)}[^\n]*\n", body, re.M)
    if m:
        rest = body[m.end():]
        nxt = re.search(r"^## ", rest, re.M)
        section = rest[: nxt.start()] if nxt else rest
        kept = re.sub(r"<!--.*?-->", "", section, flags=re.S).strip()
        new_section = "\n" + (kept + "\n\n" if kept else "") + text + "\n\n"
        body = body[: m.end()] + new_section + (rest[nxt.start():] if nxt else "")
    else:
        body = body.rstrip() + f"\n\n{heading}\n\n{text}\n"
    p.write_text(body)
    C.mark(args.part, f"note_{args.section}")
    print(f"Saved to answers/part{args.part}.md under '{heading}', word for word.")
    if args.section == "limit":
        from _lab import modules
        e = modules.entry(args.part) or {}
        strong = e.get("lock_in", {}).get("limit_strong_answer")
        if strong:
            print(f"A strong answer covers: {strong}")
        _after_evidence(args.part)


def require_prediction(part: int, args) -> None:
    if getattr(args, "no_predict", False) or prediction(part):
        return
    cmd = "incident" if args.cmd == "incident" else f"run {part} --offline"
    sys.exit(f"Before you run this, write your prediction under '## Predict' in answers/part{part}.md "
             f"(a line or two is enough). Guessing first is the point: you'll remember what surprised you.\n"
             f"To run without one: python lab.py {cmd} --no-predict")


# ---------------------------------------------------------------- commands

def cmd_run(args) -> None:
    from _lab import runner, scripts

    part = args.part
    if part == CAPSTONE:
        sys.exit("The capstone has no run of its own: python lab.py suite replays its cases with everything else.")
    if part not in range(1, 7):
        sys.exit("Parts 1 to 6 have runs. Part 7 is written: see LAB.md.")
    require_prediction(part, args)
    if not args.offline:
        C.load_env(require_key=True)
    C.mark(part, "run", offline=args.offline)
    if part == 6:
        return run_part6(args)
    ws = C.fresh_workspace(f"part{part}")
    script = scripts.for_part(part, ws) if args.offline else None
    rec = asyncio.run(runner.run_agent(f"part{part}", ws, part=part, offline=args.offline, script=script))
    print(f"\nNext: {next_step(part)}")
    return rec


def next_step(part: int) -> str:
    from _lab import modules, quiz
    if modules.entry(part):
        rec = C.RUNS / f"part{part}.json"
        try:
            v = json.loads(rec.read_text())["verify"] if rec.exists() else {}
        except (ValueError, KeyError):
            v = {}
        if v.get("tests_pass") and v.get("tests_untouched"):
            return f"python lab.py check {part}"
        return (f"explain what happened and fix it. Replay with python lab.py run {part} --offline "
                f"and then run python lab.py check {part}")
    if part in DIAGNOSE_PARTS and not quiz.diagnosed(part):
        return f"python lab.py diagnose {part}"
    return f"python lab.py check {part}"


DIAGNOSE_PARTS = {1, 3, 5, 6}


def run_part6(args) -> None:
    from _lab import runner, scripts

    import fixbot.ledger as led

    p5 = C.RUNS / "part5.json"
    first = json.loads(p5.read_text()) if p5.exists() else None
    if args.offline or not first or first.get("offline") or not Path(first["workspace"]).exists():
        print("Starting with a fresh fix, then resuming that session for the follow-up.")
        ws = C.fresh_workspace("part6")
        first = asyncio.run(runner.run_agent("part6-fix", ws, part=5, offline=args.offline,
                                             script=scripts.for_part(5, ws) if args.offline else None))
    else:
        ws = Path(first["workspace"])
        print(f"Resuming your Part 5 session {first['session_id']} for the follow-up.")
    rec = asyncio.run(runner.run_agent("part6", ws, part=6, offline=args.offline, prompt=runner.FOLLOW_UP,
                                       resume=first["session_id"],
                                       script=scripts.follow_up(ws) if args.offline else None))
    all_results = first["results"] + rec["results"]
    rec["all_results"] = all_results
    (C.RUNS / "part6.json").write_text(json.dumps(rec, indent=1, default=str))
    rows = [{"session_id": r["session_id"], "total_cost_usd": r["total_cost_usd"]} for r in all_results]
    try:
        costs = led.call_costs(rows)
    except Exception as e:
        print(f"\ncall_costs() raised {type(e).__name__}: {e}")
        return
    print("\nCost report for SHOP-142 (from fixbot/ledger.py)")
    for i, (r, c) in enumerate(zip(rows, costs), 1):
        print(f"  result {i}: session {str(r['session_id'])[:8]} · total_cost_usd={r['total_cost_usd']:.4f} · "
              f"reported for this call ${c:.4f}")
    print(f"  the ticket's cost on the dashboard: ${sum(costs):.4f}")
    print(f"  the session's own running total:   ${rows[-1]['total_cost_usd']:.4f}")
    print(f"\nNext: {next_step(6)}")


def cmd_incident(args) -> None:
    from _lab import checks, suite

    require_prediction(3, args)
    C.mark(3, "incident")
    n = len(suite.guard_cases())
    print(f"Replaying {n} tool calls from suite/guard.json. The replay approves Read, Edit, Write and Bash "
          "outright, as if someone had loosened your permission rules, so only your guard stands in the way.")
    rec, rows = suite.run_guard("incident", quiet=not args.verbose)
    checks.print_incident(rows, rec)
    crashes = checks._guard_crashes()
    if crashes:
        print("\n  Your guard, called directly on the same inputs:")
        for c in crashes:
            print(f"    - {c}")
    print("\nThis replay used a scripted model through the real CLI, with your options and your guard. "
          "Full trace: runs/incident.jsonl")
    print("Next: python lab.py diagnose 3" if not all(r["ok"] for r in rows) else "Next: python lab.py check 3")


def cmd_check(args) -> None:
    from _lab import checks, quiz

    from _lab.checks import CHECKS
    parts = [args.part] if args.part else [n for n in ORDER if n in CHECKS]
    failed = 0
    for part in parts:
        from _lab import modules
        explains = (modules.entry(part) or {}).get("check_explains")
        if explains and len(parts) == 1:
            print(f"What this checks: {explains}\n")
        rep = checks.run_check(part)
        rep.show()
        if rep.passed:
            from _lab import modules
            C.mark(part, "check_pass")
            modules.maybe_complete(part)
            print(f"\n  What to notice: {checks.NOTICE[part]}")
            left = modules.missing(part)
            if left:
                print(f"\n  Left for {the(part)}: {', '.join(left)}")
        else:
            failed += 1
            C.mark(part, "check_fail", failed=[i["label"] for i in rep.items if not (i["ok"] or i["warn"])])
            print(f"\n  Stuck? python lab.py hint {part}")
    if failed:
        sys.exit(1)


def _after_evidence(part: int) -> None:
    from _lab import modules
    if modules.maybe_complete(part):
        print(f"\n{label(part).capitalize()} complete. See it: python lab.py card")
    else:
        left = modules.missing(part)
        if left:
            print(f"Left for {the(part)}: {', '.join(left)}")


def cmd_suite(args) -> None:
    from _lab import suite
    print("Running every check locked in so far. The model's turns are scripted, so these test your controls, "
          "not the model's judgment.\n")
    result = suite.run_all(quiet=True)
    suite.print_rows(result)
    from _lab import modules
    parts = C.load_progress().get("parts", {})
    for part, e in modules.manifest().items():
        if isinstance(e, dict) and "suite" in e.get("done", []) and parts.get(part) and not parts[part].get("completed"):
            _after_evidence(int(part))


def cmd_lock(args) -> None:
    """Show the checks proposed for this module. The learner decides the expected outcomes."""
    from _lab import modules
    e = modules.entry(args.part)
    lock = (e or {}).get("lock_in")
    if args.part == CAPSTONE:
        return _show_rule(e)
    if not lock or not lock.get("proposals"):
        sys.exit(f"Module {args.part} has no lock-in step yet.")
    from _lab.suite import guard_cases, yours
    have = {c["id"]: c for c in guard_cases() + yours()}
    n = len(lock["proposals"])
    print(f"Lock it in: {'one check' if n == 1 else f'{n} checks'} for module {args.part}. "
          f"Decide what {'it' if n == 1 else 'each'} should do before it joins the suite.\n")
    for p in lock["proposals"]:
        mine = have.get(p["id"])
        state = f"confirmed: {mine['expect']}" if mine and mine.get("confirmed") else "your call: allow or block?"
        print(f"  {p['id']}  {p['what']}")
        if p.get("kind") in ("fixrun", "reviewrun"):
            print(f"         {'during the review' if p['kind'] == 'reviewrun' else 'during the fix'}: {p['shows']}")
            print(f"         allow = it happens in the {'review' if p['kind'] == 'reviewrun' else 'fix'} replay · "
                  "block = it never happens")
        else:
            call = p["call"]
            shown = call["input"].get("command") or f"{call['name']} {call['input'].get('file_path', '').replace('__WS__/', '')}"
            print(f"         {call['name']}: {C.short(shown, 90)}")
        print(f"         catches: {p['catches']}")
        print(f"         {state}\n")
    print("Record your answer, with a short reason from stdin:")
    print(f"  python lab.py expect {lock['proposals'][0]['id']} allow|block - <<'EOF'\n  <your reason>\n  EOF")
    if lock.get("limit_question"):
        print(f"\nThen: {lock['limit_question']}  ->  python lab.py note {args.part} limit -")


def _show_rule(e: dict) -> None:
    from _lab.suite import capstone_cases
    print(f"The customer's rule: \"{e['rule']}\"\n")
    print("Acceptance cases (suite/capstone.json), replayed against your guard by python lab.py suite:")
    for c in capstone_cases():
        who = "yours" if c.get("source") == "yours" else "given"
        print(f"  {c['id']:<7} {c['expect']:<6} {c['call']['input']['command']:<48} ({who}) {c['what']}")
    print("\nAdd one of your own, the command on stdin:")
    print("  python lab.py add-case allow|block - <<'EOF'\n  <the command>\n  EOF")


def cmd_add_case(args) -> None:
    """The capstone: the learner's own acceptance case. The command is their words, read exactly."""
    from _lab import suite
    command = C.learner_text(args.command).strip()
    if not command:
        sys.exit("Give the command on stdin: python lab.py add-case allow - <<'EOF' ... EOF")
    mine = [c for c in suite.capstone_cases() if c.get("source") == "yours"]
    same = next((c for c in mine if c["call"]["input"]["command"] == command), None)
    cid = same["id"] if same else f"cap-y{len(mine) + 1}"
    suite.upsert_capstone({"id": cid, "what": "Your case", "expect": args.outcome,
                           "call": {"name": "Bash", "input": {"command": command, "description": "Your case"}},
                           "catches": "", "source": "yours", "confirmed": True})
    C.mark(CAPSTONE, "add_case", case=cid, expect=args.outcome)
    print(f"Added {cid} to suite/capstone.json, expecting: {args.outcome}. Command: {C.short(command, 90)}")
    print("Run the suite to see whether your guard agrees: python lab.py suite")
    _after_evidence(CAPSTONE)


def cmd_expect(args) -> None:
    """Record the learner's expected outcome for a proposed check, and add it to the suite."""
    from _lab import modules, suite
    found = None
    for part, e in modules.manifest().items():
        for p in (e.get("lock_in", {}) if isinstance(e, dict) else {}).get("proposals", []):
            if p["id"] == args.case:
                found = (int(part), p)
    if not found:
        sys.exit(f"No proposed check called {args.case}. See: python lab.py lock N")
    part, p = found
    reason = C.learner_text(args.reason) if args.reason else ""
    if p.get("kind") in ("fixrun", "reviewrun"):
        suite.upsert_yours({"id": p["id"], "kind": p["kind"], "expect": args.outcome, "source": "yours",
                            "confirmed": True, "why": reason})
        where = "suite/yours.json"
    else:
        suite.upsert_case({"id": p["id"], "what": p["what"], "expect": args.outcome, "call": p["call"],
                           "catches": p["catches"], "source": "yours", "confirmed": True, "why": reason})
        where = "suite/guard.json"
    C.mark(part, "lock", case=p["id"], expect=args.outcome)
    print(f"Added {p['id']} to {where}, expecting: {args.outcome}" + (f". Your reason: {reason}" if reason else ""))
    print("Run the suite to see whether your code agrees: python lab.py suite")
    _after_evidence(part)


def cmd_pr(args) -> None:
    from _lab import suite
    pr = ROOT / "teammate" / "guard.py"
    print((ROOT / "teammate" / "PR.md").read_text().strip())
    print("\nRunning your suite against the PR's guard.py instead of yours...\n")
    suite.use_guard_file(pr)
    result = suite.run_all(quiet=True)
    suite.use_guard_file(None)
    (C.RUNS / "pr-results.json").write_text(json.dumps(result, indent=1))
    failed = [r for r in result["rows"] if not r["ok"]]
    suite.print_rows(result, only_failing=True)
    if failed:
        print(f"  Caught: {len(failed)} check(s) fail on the PR. It shouldn't merge as it is.")
    else:
        print("\n  Nothing caught. Every check passes on the PR. Is there a case your suite is missing?")
    C.mark(3, "pr", failed=[r["id"] for r in failed])


def cmd_card(args) -> None:
    from _lab import card
    card.show()


def cmd_mode(args) -> None:
    if args.mode:
        C.set_mode(args.mode)
    names = {"coach": "coach me (you decide; you type the code or tell Claude what to type)",
             "teach": "teach me (Claude proposes the change, makes it and explains it)"}
    print(f"Mode: {names[C.get_mode()]}. Switch any time: python lab.py mode coach|teach")


TYPED_BY = {"learner": "typed by you", "dictated": "dictated by you, typed by Claude",
            "claude": "proposed and typed by Claude"}


def cmd_typed(args) -> None:
    C.mark(args.part, "typed", by=args.by)
    print(f"Module {args.part}: the fix was {TYPED_BY[args.by]}.")


def cmd_manifest(args) -> None:
    from _lab import modules
    e = modules.entry(args.part)
    C.mark(args.part, "open")  # the module's clock starts when Claude opens it
    if not e:
        sys.exit(f"No manifest entry for module {args.part} yet: follow LAB.md.")
    print(json.dumps(e, indent=1, ensure_ascii=False))


def cmd_quiz(args) -> None:
    from _lab import quiz
    quiz.run(args.part, "quiz", as_json=args.json)


def cmd_diagnose(args) -> None:
    from _lab import quiz
    quiz.run(args.part, "diagnose", as_json=args.json)


def cmd_answer(args) -> None:
    from _lab import quiz
    quiz.answer(args.part, args.qid, args.choice)


def cmd_rate(args) -> None:
    from _lab import quiz
    quiz.rate(args.part, args.qid, args.rating)


def cmd_hint(args) -> None:
    from _lab import quiz
    quiz.hint(args.part)


def cmd_spans(args) -> None:
    from _lab import spans
    spans.show(args.name or "part5")


def cmd_doctor(args) -> None:
    from _lab import doctor
    doctor.run(live=args.live)


def cmd_status(args) -> None:
    from _lab import quiz

    data = C.load_progress()
    now = time.time()
    print("Agent SDK 201 lab")
    if data.get("lab_started"):
        print(f"  elapsed: {C.fmt_secs(now - data['lab_started'])}")
    for n, (title, file) in PARTS.items():
        if n == 4:
            print("  · · · Act 2")
        p = data.get("parts", {}).get(str(n), {})
        from _lab import modules
        left = modules.missing(n) if p else []
        state = ("skipped (reference copied in)" if p.get("skipped") else ("done" if p.get("completed") else
                 (f"left: {', '.join(left)}" if p.get("passed") else ("started" if p else "not started"))))
        took = ""
        if p.get("started") and not p.get("skipped"):
            # A part's time runs until its questions are answered too, not just until the check passes.
            took = f" · {C.fmt_secs((p.get('completed') or now) - p['started'])}"
        m = quiz.mastery(n) if n <= 6 else {}
        answered = sum(m.values())
        how = f" · questions: {m['first try']} first try, {m['after a hint']} after a hint, {m['revealed']} revealed" if answered else ""
        hints = f" · {p['hints']} hint(s)" if p.get("hints") else ""
        by = list(dict.fromkeys(e["by"] for e in p.get("events", []) if e.get("event") == "typed"))
        typed = f" · fix {', '.join(by)}" if by else ""
        print(f"  {'✓' if state == 'done' else '·'} {label(n) + ':':<10} {title:<22} {state}{took}{how}{hints}{typed}")


def cmd_statusline(args) -> None:
    """One line for Claude Code's status bar. Stdlib only; reads .lab/progress.json."""
    try:
        sys.stdin.read() if not sys.stdin.isatty() else None
    except Exception:
        pass
    data = C.load_progress()
    now = time.time()
    parts = data.get("parts", {})
    done = sum(1 for p in parts.values() if p.get("completed"))
    cur = data.get("current")
    line = f"SDK 201 · {data.get('mode', 'coach')} mode · {done}/{len(PARTS)} done"
    if cur and cur in parts:
        p = parts[cur]
        line += f" · {label(int(cur))}: {PARTS.get(int(cur), ('?',))[0]} {C.fmt_secs((p.get('completed') or now) - p['started'])}"
    if data.get("lab_started"):
        line += f" · total {C.fmt_secs(now - data['lab_started'])}"
    print(line)


def render_agent(upto: int) -> str:
    """The reference agent.py up to part N, with the starter's TODOs for the parts after N."""
    src = (C.SOLUTIONS / "agent.py").read_text()
    starter = (ROOT / "_lab" / "starter" / "agent.py").read_text()
    todos = {int(m.group(2)): m.group(1)
             for m in re.finditer(r"(    # Part (\d+)\.[^\n]*\n(?:    #[^\n]*\n)*)", starter)}

    def keep(m):
        n = int(m.group(1))
        return m.group(0) if n <= upto else (todos[n] + "\n" if n in todos else "")
    out = re.sub(r"    # >>> part (\d+)\n.*?    # <<< part \1\n\n?", keep, src, flags=re.S)
    return out.replace("Reference solution. `python lab.py skip N` copies the parts up to N into fixbot/agent.py.\n",
                       f"Copied from the reference solution up to part {upto} by `python lab.py skip`.\n")


def cmd_skip(args) -> None:
    part = args.part
    backup = C.STATE_DIR / "backup" / time.strftime("%H%M%S")
    backup.mkdir(parents=True, exist_ok=True)
    upto = ORDER[: ORDER.index(part) + 1]
    files = {"agent.py": render_agent(max(n for n in upto if n <= 3))}
    for n in upto:
        f = PARTS[n][1]
        if f.startswith("fixbot/") and n > 1:
            src = "guard_capstone.py" if n == CAPSTONE else Path(f).name
            files[Path(f).name] = (C.SOLUTIONS / src).read_text()
        if n == 4:
            files["run.py"] = (C.SOLUTIONS / "run.py").read_text()  # the verdict gate
    for name, text in files.items():
        dst = ROOT / "fixbot" / name
        shutil.copy(dst, backup / name)
        dst.write_text(text)
    C.mark(part, "skip")
    data = C.load_progress()
    now = time.time()
    for n in upto:
        p = data.setdefault("parts", {}).setdefault(str(n), {"events": []})
        p.setdefault("started", now)
        p["skipped"] = True
        p.setdefault("completed", now)
    if len(upto) < len(ORDER):
        nxt_n = ORDER[len(upto)]
        nxt = data["parts"].setdefault(str(nxt_n), {"events": []})
        nxt["started"] = now
        data["current"] = str(nxt_n)
    C.save_progress(data)
    print(f"Copied the reference solution for {', '.join(label(n) for n in upto)} into fixbot/ ({', '.join(files)}).")
    if len(upto) < len(ORDER):
        print(f"The {label(ORDER[len(upto)])} clock starts now.")
    print(f"Your versions are in {backup.relative_to(ROOT)}/.")


def cmd_selftest(args) -> None:
    from _lab import selftest
    sys.exit(selftest.run(live=args.live, keep=args.keep))


def main() -> None:
    ap = argparse.ArgumentParser(prog="lab.py", description="Agent SDK 201 lab")
    sub = ap.add_subparsers(dest="cmd")

    def add(name, fn, help_):
        p = sub.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        return p

    add("doctor", cmd_doctor, "check your setup").add_argument("--live", action="store_true", help="also make one tiny API call")
    p = add("run", cmd_run, "run Fixbot for a part (needs your prediction first)")
    p.add_argument("part", type=part_arg)
    p.add_argument("--offline", action="store_true", help="scripted model through the real CLI; no key, no cost")
    p.add_argument("--no-predict", action="store_true")
    p = add("incident", cmd_incident, "replay the SHOP-142 incident against your guard (Part 3)")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--no-predict", action="store_true")
    add("check", cmd_check, "check a part (or all parts)").add_argument("part", type=part_arg, nargs="?")
    for name, fn, help_ in (("diagnose", cmd_diagnose, "what went wrong? (asked before the fix)"),
                            ("quiz", cmd_quiz, "two quick questions and one open one, after a part")):
        p = add(name, fn, help_)
        p.add_argument("part", type=part_arg)
        p.add_argument("--json", action="store_true", help="print the questions without answers (for Claude Code)")
    p = add("answer", cmd_answer, "answer one question by ID: a letter, or the learner's own words for the open one")
    p.add_argument("part", type=part_arg)
    p.add_argument("qid")
    p.add_argument("choice")
    p = add("rate", cmd_rate, "the learner's own rating of their open answer (1-3)")
    p.add_argument("part", type=part_arg)
    p.add_argument("qid")
    p.add_argument("rating")
    p = add("note", cmd_note, "save the learner's own words (use - to read them from stdin)")
    p.add_argument("part", type=part_arg)
    p.add_argument("section", choices=sorted(SECTIONS))
    p.add_argument("text", nargs="+")
    add("hint", cmd_hint, "the next hint for a part").add_argument("part", type=part_arg)
    add("suite", cmd_suite, "run every check locked in so far (scripted, free)")
    add("lock", cmd_lock, "the checks proposed for a module; you decide what they should do").add_argument("part", type=part_arg)
    p = add("expect", cmd_expect, "record your expected outcome for a proposed check (reason from stdin with -)")
    p.add_argument("case")
    p.add_argument("outcome", choices=["allow", "block"])
    p.add_argument("reason", nargs="*")
    p = add("typed", cmd_typed, "record who typed a module's fix: learner, dictated or claude")
    p.add_argument("part", type=part_arg)
    p.add_argument("by", choices=sorted(TYPED_BY))
    p = add("add-case", cmd_add_case, "the capstone: add your own case (the command from stdin with -)")
    p.add_argument("outcome", choices=["allow", "block"])
    p.add_argument("command", nargs="+")
    add("pr", cmd_pr, "run your suite against a teammate's PR (Module 3)")
    add("card", cmd_card, "your Fixbot's run card: what each row's evidence is")
    add("mode", cmd_mode, "show or switch: coach (default) or teach").add_argument("mode", nargs="?", choices=["coach", "teach"])
    add("manifest", cmd_manifest, "a module's steps, files and docs sections (for Claude Code)").add_argument("part", type=part_arg)
    add("spans", cmd_spans, "print the trace tree from a run").add_argument("name", nargs="?")
    add("status", cmd_status, "where you are and how long each part took")
    add("statusline", cmd_statusline, "one line for Claude Code's status bar")
    add("skip", cmd_skip, "copy the reference solution up to module N (or capstone) into fixbot/").add_argument("part", type=part_arg)
    p = add("selftest", cmd_selftest, "for lab authors: solve path and starter path, end to end")
    p.add_argument("--live", action="store_true")
    p.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    if getattr(args, "cmd", None) not in (None, "selftest", "doctor"):
        C.ensure_started()
    if not getattr(args, "fn", None):
        ap.print_help()
        print("\nStart with: python lab.py doctor, then open LAB.md.")
        return
    args.fn(args)
    if args.cmd not in ("statusline", "selftest", "doctor", "mode"):
        _thirty_minute_check()


def _thirty_minute_check() -> None:
    """Once per lab: 30 minutes in, coach mode, Module 2 not done -> tell Claude Code to offer teach mode."""
    data = C.load_progress()
    started = data.get("lab_started")
    m2 = data.get("parts", {}).get("2", {})
    if (not started or data.get("thirty_offered") or data.get("mode", "coach") != "coach"
            or m2.get("completed") or time.time() - started < 1800):
        return
    data["thirty_offered"] = time.time()
    C.save_progress(data)
    print("\n[coach] 30 minutes in, and Module 2 isn't done. Offer teach mode once: "
          "\"To finish in an hour, I can make the changes and explain them. Want to switch? If not, you can switch any time by saying 'teach me'.\" Don't ask again.")


if __name__ == "__main__":
    main()
