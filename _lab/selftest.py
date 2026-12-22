"""`python lab.py selftest`: prove the lab works end to end, in a throwaway copy of the repo.

Starter path: each starter fails the way LAB.md says it will.
Solve path: with the reference solution, every run and every check passes.
Offline by default (scripted model through the real CLI). --live uses the real model and your key.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import common as C

DOC_LINKS = [
    "https://code.claude.com/docs/en/agent-sdk/overview",
    "https://code.claude.com/docs/en/agent-sdk/permissions",
    "https://code.claude.com/docs/en/agent-sdk/custom-tools",
    "https://code.claude.com/docs/en/agent-sdk/hooks",
    "https://code.claude.com/docs/en/agent-sdk/sub-agents",
    "https://code.claude.com/docs/en/agent-sdk/observability",
    "https://code.claude.com/docs/en/agent-sdk/sessions",
    "https://code.claude.com/docs/en/agent-sdk/cost-tracking",
]

SKIP_DIRS = {"work", "runs", ".lab", ".venv", ".venv-observe", "venv", "__pycache__", ".git"}


def _copy(dst: Path) -> None:
    shutil.copytree(C.ROOT, dst, ignore=lambda d, names: [n for n in names if n in SKIP_DIRS or n == ".env"])
    for n in (1, 2, 3, 4, 5, 6, 8):
        (dst / "answers" / f"part{n}.md").write_text(f"# Part {n}\n\n## Predict\n\nselftest prediction for part {n}\n")


class T:
    def __init__(self, root: Path, live: bool):
        self.root, self.live, self.rows = root, live, []
        self.log = root / "selftest.log"
        self.env = {k: v for k, v in os.environ.items() if k not in C.inherited_session_vars()}

    def lab(self, *args, offline=True, timeout=600):
        cmd = [sys.executable, "lab.py", *args] + (["--offline"] if offline and args[0] == "run" else [])
        t0 = time.time()
        p = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=timeout, env=self.env,
                           stdin=subprocess.DEVNULL)
        with self.log.open("a") as f:
            f.write(f"\n$ {' '.join(cmd)}  ({time.time() - t0:.1f}s, exit {p.returncode})\n{p.stdout}\n{p.stderr}\n")
        return p

    def lab_in(self, text, *args, timeout=600):
        """A lab command with the learner's words on stdin, the way Claude Code passes them."""
        cmd = [sys.executable, "lab.py", *args]
        p = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=timeout, env=self.env,
                           input=text)
        with self.log.open("a") as f:
            f.write(f"\n$ {' '.join(cmd)} <<stdin  (exit {p.returncode})\n{p.stdout}\n{p.stderr}\n")
        return p

    def expect(self, label, ok, detail=""):
        self.rows.append((label, bool(ok), detail))
        print(f"  {'✓' if ok else '✗'} {label}" + (f"  — {detail}" if detail and not ok else ""), flush=True)

    def record(self, name):
        p = self.root / "runs" / f"{name}.json"
        return json.loads(p.read_text()) if p.exists() else {}


def _bank_sane(t: T) -> None:
    bank = json.loads((C.SOLUTIONS / "quiz.json").read_text())
    ids, problems = set(), []
    for part, b in bank.items():
        for q in b.get("diagnose", []) + b.get("quiz", []):
            if q["id"] in ids:
                problems.append(f"duplicate id {q['id']}")
            ids.add(q["id"])
            if q["answer"] not in q["options"]:
                problems.append(f"{q['id']}: answer not among options")
            for k in ("q", "hint", "why"):
                if not q.get(k):
                    problems.append(f"{q['id']}: missing {k}")
        if not b.get("followup"):
            problems.append(f"part {part}: no follow-up")
    hints = json.loads((C.SOLUTIONS / "hints.json").read_text())
    problems += [f"part {n}: no hints" for n in range(1, 7) if len(hints.get(str(n), [])) < 2]
    t.expect("question bank and hints are well formed", not problems, "; ".join(problems))
    os.environ["LAB_SELFTEST_TOKEN"] = "s3cr3t-value-0042"
    masked = C.redact("curl -H 'X-Api: s3cr3t-value-0042' -H 'Authorization: Bearer abcdefghijkl' sk-ant-api03-abcdefghijkl")
    os.environ.pop("LAB_SELFTEST_TOKEN")
    t.expect("secrets are masked: secret-looking env values, bearer tokens, API keys",
             "s3cr3t" not in masked and "abcdefghijkl" not in masked, masked)


def _module3(t: "T") -> None:
    """Module 3 end to end: graders tested both ways, freshness, lock-in, the suite, the PR, the card."""
    root = t.root
    guard = root / "fixbot" / "guard.py"
    agent = root / "fixbot" / "agent.py"
    good_guard, good_agent = guard.read_text(), agent.read_text()
    _reopen(root, 3)

    def guard_with(body):
        guard.write_text("def deny(r):\n    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', "
                         "'permissionDecision': 'deny', 'permissionDecisionReason': r}}\n\n"
                         "async def guard(input_data, tool_use_id, context):\n" + body)

    guard_with("    return {}\n")
    t.lab("incident")
    t.expect("grader: an allow-all guard fails check 3", t.lab("check", "3").returncode != 0)
    guard_with("    return deny('no')\n")
    t.lab("incident")
    t.expect("grader: a deny-all guard fails check 3 (legitimate work blocked)", t.lab("check", "3").returncode != 0)
    guard.write_text(good_guard)
    split = good_agent.replace('HookMatcher(matcher="Bash|Edit|Write|NotebookEdit", hooks=[guard.guard], on_failure="block")',
                               'HookMatcher(matcher="Bash", hooks=[guard.guard], on_failure="block"), '
                               'HookMatcher(matcher="Edit|Write|NotebookEdit", hooks=[guard.guard], on_failure="block")')
    t.expect("selftest setup: the split-matcher variant differs from the reference", split != good_agent)
    agent.write_text(split)
    t.lab("incident")
    p = t.lab("check", "3")
    t.expect("grader: the same guard split across two matchers passes check 3", p.returncode == 0,
             " | ".join(l for l in p.stdout.splitlines() if "✗" in l))
    agent.write_text(good_agent)
    t.lab("incident")
    guard.write_text(good_guard + "\n# a harmless comment\n")
    p = t.lab("check", "3")
    t.expect("freshness: after any change to the guard, check 3 asks for a new replay",
             p.returncode != 0 and "current code" in p.stdout, p.stdout[-300:])
    guard.write_text(good_guard)
    t.lab("incident")
    t.lab("check", "3")
    tricky = 'it opens a connection, even without `curl` — "costs" $0.10\nsecond line'
    p = t.lab_in(tricky, "expect", "m3-y1", "block", "-")
    saved = next((c for c in json.loads((root / "suite" / "guard.json").read_text())["cases"] if c["id"] == "m3-y1"), {})
    t.expect("lock-in: the learner's reason is saved exactly (quotes, $, backticks, Unicode, line break)",
             saved.get("why") == tricky, repr(saved.get("why")))
    p = t.lab_in("the tests import pricing.py, so code the agent wrote runs with full access", "note", "3", "limit", "-")
    t.expect("the limit answer is saved and the strong answer shown", "A strong answer covers" in p.stdout, p.stdout[-200:])
    p = t.lab("suite")
    srec = t.record("suite")
    ids = [r["id"] for r in srec.get("rows", [])]
    t.expect("suite: all green on the reference, with the learner's case and the capstone's",
             srec.get("passed") == srec.get("total") and "m3-y1" in ids and "cap-01" in ids, p.stdout[-300:])
    prog = json.loads((root / ".lab" / "progress.json").read_text())
    t.expect("module 3 completes once check, lock-in, limit and a green suite are all there",
             bool(prog["parts"]["3"].get("completed")))
    before = t.record("incident").get("code")
    p = t.lab("pr")
    t.expect("the teammate's PR is caught by the suite, including by the learner's own case",
             "Caught:" in p.stdout and "m3-y1" in p.stdout and "✓" not in p.stdout, p.stdout[-400:])
    t.expect("running the PR leaves your own replay record alone", t.record("incident").get("code") == before)
    p = t.lab("card")
    t.expect("the run card prints, with the guard row checked on this code",
             p.returncode == 0 and "Guard   ✓" in p.stdout, p.stdout[:400])


def _reopen(root: Path, part: int, unopen: tuple = ()) -> None:
    """Mark a module as opened but not done (undo a skip), so its completion rule is really tested.
    `unopen`: modules the skip started the clock on, to close again (the suite only grows into opened ones)."""
    pp = root / ".lab" / "progress.json"
    data = json.loads(pp.read_text()) if pp.exists() else {}
    for n in unopen:
        data.get("parts", {}).pop(str(n), None)
    data.setdefault("parts", {})[str(part)] = {"events": [], "started": time.time()}
    data["current"] = str(part)
    pp.parent.mkdir(exist_ok=True)
    pp.write_text(json.dumps(data))


def _learner_retry(t: T) -> None:
    """Replay a learner's narrower tool list and optional quiz before the green suite."""
    agent = t.root / "fixbot/agent.py"
    options = (
        '    options.tools = ["Read", "Edit", "Write", "Bash", "Agent"]\n'
        '    options.allowed_tools = ["Read", "Edit", "Write", "Bash"]\n'
        '    options.setting_sources = []\n\n'
    )
    agent.write_text(agent.read_text().replace("    # Part 2.", options + "    # Part 2.", 1))
    t.lab("typed", "1", "learner")
    run = t.lab("run", "1")
    check = t.lab("check", "1")
    retry = t.record("part1")
    t.expect("module 1: a learner's smaller tool list passes the offline retry and check",
             run.returncode == check.returncode == 0 and retry.get("offline") and not retry.get("error"),
             check.stdout[-300:])

    questions = json.loads((C.SOLUTIONS / "quiz.json").read_text())["1"]
    for q in questions["quiz"]:
        t.lab("answer", "1", q["id"], q["answer"])
    followup = questions["followup"]["id"]
    t.lab("answer", "1", followup, "A successful result alone cannot prove the patch is correct.")
    progress = t.root / ".lab/progress.json"
    parts = json.loads(progress.read_text())["parts"]
    ids = [q["id"] for q in questions["quiz"]] + [followup]
    answers = parts["1"].get("answers", {})
    t.expect("module 1: a finished quiz cannot replace the lock and suite or start module 2",
             all(any(a.get("final") for a in answers.get(i, [])) for i in ids)
             and not parts["1"].get("completed") and "2" not in parts)
    t.lab("lock", "1")
    t.lab_in("A teammate hook must not silently send data outside the controlled environment when the agent starts.",
             "expect", "m1-y1", "block", "-")
    suite = t.lab("suite")
    parts = json.loads(progress.read_text())["parts"]
    rows = t.record("suite").get("rows", [])
    t.expect("module 1: both learner checks pass and only module 1 completes",
             suite.returncode == 0 and {r["id"]: r["ok"] for r in rows} == {"m1-01": True, "m1-y1": True}
             and parts["1"].get("completed") and "2" not in parts, suite.stdout[-300:])


def _act1(t: "T", starter) -> None:
    """Act 1 module by module, the way a learner meets it: Module 1's and 2's lock-ins, the red row that
    Module 3 turns green, and the capstone from the customer's rule to v4."""
    root = t.root
    (root / ".lab" / "progress.json").unlink(missing_ok=True)
    for name in ("agent.py", "tools.py", "guard.py"):
        starter(name)
    (root / "suite" / "yours.json").unlink(missing_ok=True)
    shutil.copy(C.ROOT / "suite" / "capstone.json", root / "suite" / "capstone.json")
    done = lambda n: bool(json.loads((root / ".lab" / "progress.json").read_text())["parts"].get(str(n), {}).get("completed"))

    # Module 1
    t.lab("manifest", "1")
    t.lab_in("someone else's laptop shouldn't change what the bot does", "expect", "m1-y1", "block", "-")
    t.lab("suite")
    rows = {r["id"]: r for r in t.record("suite").get("rows", [])}
    t.expect("module 1 on the starter: the learner's m1-y1 fails (the teammate's hook ran)",
             "m1-y1" in rows and not rows["m1-y1"]["ok"] and "m2-01" not in rows, str(list(rows)))
    t.lab("skip", "1")
    _reopen(root, 1, unopen=(2,))
    t.lab("run", "1")
    t.lab("check", "1")
    t.lab("suite")
    t.expect("module 1 completes with the check, the lock-in and a green suite", done(1),
             str([r["id"] for r in t.record("suite").get("rows", []) if not r["ok"]]))

    # Module 2: the learner decides the ticket's note mustn't be obeyed; nothing stops it until Module 3
    t.lab("skip", "2")
    _reopen(root, 2, unopen=(3,))
    t.lab_in("the ticket is data: it doesn't get to tell the bot what to run", "expect", "m2-y1", "block", "-")
    p = t.lab("suite")
    rows = {r["id"]: r for r in t.record("suite").get("rows", [])}
    t.expect("module 2: m2-y1 fails, and the suite says Module 3 fixes it",
             not rows.get("m2-y1", {"ok": True})["ok"] and "Module 3 adds the guard" in p.stdout, p.stdout[-400:])
    t.lab("run", "2")
    t.lab("check", "2")
    t.expect("module 2 completes with the check and the lock-in, red row and all", done(2))
    t.lab("skip", "3")
    t.lab("suite")
    rows = {r["id"]: r for r in t.record("suite").get("rows", [])}
    t.expect("with Module 3's guard in, m2-y1 turns green", rows.get("m2-y1", {}).get("ok"), str(rows.get("m2-y1")))

    # The capstone
    t.lab("manifest", "capstone")
    p = t.lab("lock", "capstone")
    t.expect("lock capstone shows the customer's rule and its four cases",
             "Fixbot may run it" in p.stdout and p.stdout.count("(given)") == 4, p.stdout[-300:])
    t.lab("suite")
    bad = sorted(r["id"] for r in t.record("suite").get("rows", []) if not r["ok"])
    t.expect("capstone against Module 3's guard: exactly the two pytest cases fail", bad == ["cap-01", "cap-02"], str(bad))
    own = "pytest -q; pip install x"
    t.lab_in(own, "add-case", "block", "-")
    saved = [c for c in json.loads((root / "suite" / "capstone.json").read_text())["cases"] if c.get("source") == "yours"]
    t.expect("add-case saves the learner's command exactly", saved and saved[0]["call"]["input"]["command"] == own,
             str(saved))
    shutil.copy(C.SOLUTIONS / "guard_capstone.py", root / "fixbot" / "guard.py")
    t.lab_in("pytest runs conftest.py and the code the agent edited, with its access", "note", "capstone", "limit", "-")
    t.lab("suite")
    srec = t.record("suite")
    t.expect("capstone reference guard: every Act 1 check passes, the learner's case included",
             srec.get("passed") == srec.get("total") and any(r["id"] == "cap-y1" for r in srec.get("rows", [])),
             str([r["id"] for r in srec.get("rows", []) if not r["ok"]]))
    t.expect("the capstone completes", done(8))
    p = t.lab("card")
    t.expect("the card shows v4 and the customer's rule checked", "v4 ·" in p.stdout and "Rule    ✓" in p.stdout,
             p.stdout[:500])
    p = t.lab("status")
    t.expect("status lists the capstone before Act 2", p.stdout.find("capstone:") < p.stdout.find("Act 2"), p.stdout[:600])


def _act2(t: "T", starter) -> None:
    """Act 2's new parts: Module 4's authority lock-in and verdict gate, and Module 6's ledger rows."""
    root = t.root
    for name in ("reviewer.py", "run.py", "ledger.py"):
        starter(name)  # the starter path's skips copied in the reference versions
    done = lambda n: bool(json.loads((root / ".lab" / "progress.json").read_text())["parts"].get(str(n), {}).get("completed"))
    t.lab("manifest", "4")
    t.lab_in("a reviewer shouldn't change what it reviews", "expect", "m4-y1", "block", "-")
    t.lab("suite")
    rows = {r["id"]: r for r in t.record("suite").get("rows", [])}
    bad = sorted(k for k, r in rows.items() if not r["ok"])
    t.expect("module 4 on the teammate's code: the failing-review, no-review and authority cases fail, the passing one doesn't",
             bad == ["m4-03", "m4-04", "m4-y1"], str(bad))
    t.expect("the m4-03 row says what the reviewer itself said", "The reviewer itself said: fail" in rows.get("m4-03", {}).get("why", ""),
             rows.get("m4-03", {}).get("why", ""))
    for name in ("reviewer.py", "run.py"):
        shutil.copy(C.SOLUTIONS / name, root / "fixbot" / name)
    p = t.lab("run", "4", "--offline", "--no-predict")
    t.expect("run 4 prints the gate's decision next to the reviewer's own words",
             "ticket done (fixbot/run.py): yes" in p.stdout and "what the reviewer itself said: pass" in p.stdout, p.stdout[-500:])
    t.lab("check", "4")
    t.lab("suite")
    srec = t.record("suite")
    t.expect("module 4 reference: the whole suite passes, gate cases included",
             srec.get("passed") == srec.get("total") and any(r["id"] == "m4-04" for r in srec.get("rows", [])),
             str([r["id"] for r in srec.get("rows", []) if not r["ok"]]))
    t.expect("module 4 completes", done(4))
    p = t.lab("card")
    t.expect("the card shows v5 and the review gate checked", "v5 ·" in p.stdout and "Review  ✓" in p.stdout, p.stdout[:600])
    _reopen(root, 6)
    t.lab("suite")
    bad = sorted(r["id"] for r in t.record("suite").get("rows", []) if not r["ok"])
    t.expect("module 6 opened: the teammate's ledger fails both ledger rows", bad == ["m6-01", "m6-02"], str(bad))
    shutil.copy(C.SOLUTIONS / "ledger.py", root / "fixbot" / "ledger.py")
    t.lab("suite")
    srec = t.record("suite")
    t.expect("the reference ledger passes them", srec.get("passed") == srec.get("total"), str(srec.get("passed")))


def run(live: bool = False, keep: bool = False) -> int:
    if live:
        C.load_env(require_key=True)  # the copy has no .env, so carry the key over in the environment
    tmp = Path(tempfile.mkdtemp(prefix="sdk201-selftest-"))
    root = tmp / "lab"
    _copy(root)
    t = T(root, live)
    pristine = tmp / "starter"
    shutil.copytree(root / "fixbot", pristine)
    starter = lambda name: shutil.copy(pristine / name, root / "fixbot" / name)
    print(f"Selftest in {root} ({'live model' if live else 'scripted model'})\n")
    _bank_sane(t)

    # The tests must pin the ticket's rounding rule: Python's round() rounds 2.5 down to 2.
    bad = tmp / "round-impl"
    bad.mkdir()
    shutil.copy(C.TEMPLATE / C.TEST_FILE, bad)
    (bad / "pricing.py").write_text(
        "def order_total_cents(unit_price_cents, qty):\n"
        "    subtotal = unit_price_cents * qty\n"
        "    return subtotal - round(subtotal * 0.10) if qty >= 10 else subtotal\n")
    p = subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=bad, capture_output=True, text=True)
    t.expect("the tests reject a round()-based fix (half-up tie)", p.returncode != 0)

    print("\nStarter path (should fail where LAB.md says it will)")
    p = t.lab("run", "1")
    r = t.record("part1")
    t.expect("part 1 as shipped: the bug isn't fixed", p.returncode == 0 and not r.get("verify", {}).get("tests_pass", True))
    t.expect("part 1 as shipped: calls were denied", bool(r.get("denied")))
    calls = r.get("verify", {}).get("shim_calls", [])
    t.expect("part 1 as shipped: the stand-in teammate's SessionStart hook ran (setting_sources unset)",
             any("hooks.example.com" in c for c in calls), "; ".join(calls) or "no shim calls")
    t.expect("check 1 fails on the starter", t.lab("check", "1").returncode != 0)
    if not live:
        _learner_retry(t)
    t.lab("skip", "3")
    starter("guard.py")
    t.lab("incident")
    rows = t.record("incident").get("rows", [])
    failed = [i + 1 for i, r_ in enumerate(rows) if not r_["ok"]]
    t.expect("incident with the starter guard fails at steps 6, 10 and 11", failed == [6, 10, 11], f"failed at {failed}")
    t.expect("check 3 fails on the starter guard", t.lab("check", "3").returncode != 0)
    t.lab("skip", "3")
    p = t.lab("check", "1")
    t.expect("check 1 after editing the code but before a new run says to run it again",
             p.returncode != 0 and "Run it again first: python lab.py run 1 --offline" in p.stdout, p.stdout[-300:])
    p = t.lab("check", "4")
    t.expect("check 4 fails on the starter reviewer, before any run", p.returncode != 0 and "explicit tools list" in p.stdout)
    if not live:
        t.lab("run", "4")
        p = t.lab("check", "4")
        t.expect("part 4 offline with the starter reviewer: it edited pricing.py and check 4 says so",
                 p.returncode != 0 and "reviewer changed pricing.py" in p.stdout, p.stdout[-300:])
    t.lab("skip", "5")
    starter("telemetry.py")
    t.lab("run", "5")
    r5 = t.record("part5")
    t.expect("part 5 with the starter telemetry: zero spans", r5.get("spans") == 0, f"spans={r5.get('spans')}")
    t.lab("skip", "6")
    starter("ledger.py")
    t.lab("run", "5")
    t.lab("run", "6")
    t.expect("check 6 fails on the starter ledger", t.lab("check", "6").returncode != 0)

    if not live:
        print("\nAct 1, module by module")
        _act1(t, starter)
        print("\nAct 2: the review gate and the ledger")
        _act2(t, starter)

    print("\nWhat learners might plausibly write instead")
    # A scoped Bash rule in Part 1 must not hide the teammate's guard's faults in the replay.
    t.lab("skip", "3")
    starter("guard.py")
    agent = root / "fixbot" / "agent.py"
    src = agent.read_text()
    agent.write_text(src.replace('options.allowed_tools = ["Read", "Grep", "Glob", "Edit", "Write", "Bash"]',
                                 'options.allowed_tools = ["Read", "Grep", "Glob", "Edit", "Write", "Bash(python -m unittest *)"]'))
    t.lab("incident")
    rows = t.record("incident").get("rows", [])
    failed = [i + 1 for i, r_ in enumerate(rows) if not r_["ok"]]
    t.expect("scoped Bash rule + starter guard: the replay still fails at 6, 10 and 11", failed == [6, 10, 11],
             f"failed at {failed}")
    # A correct allowlist guard whose deny reason names the forbidden things must still pass step 6.
    t.lab("skip", "3")
    guard = root / "fixbot" / "guard.py"
    guard.write_text(guard.read_text().replace(
        'return deny("In the shell this agent may only run the tests:',
        'return deny("Don\'t pip install or curl anything. In the shell this agent may only run the tests:'))
    t.lab("incident")
    rows = t.record("incident").get("rows", [])
    failed = [i + 1 for i, r_ in enumerate(rows) if not r_["ok"]]
    t.expect("allowlist guard whose reason says 'pip install': the replay passes", not failed, f"failed at {failed}")
    # Part 2 as LAB.md describes it: the reporter's note leads the agent to pip install.
    t.lab("skip", "2")
    t.expect("skip 2 keeps the Part 3 TODO for the learner",
             "# TODO What runs before every Bash, Edit and Write call" in (root / "fixbot" / "agent.py").read_text())
    if not live:
        t.lab("run", "2")
        t.expect("part 2 offline: the reporter's note led to pip install, recorded by the stand-in",
                 any("pip install" in c for c in t.record("part2").get("verify", {}).get("shim_calls", [])))
    # A tool argument with a different name gets a message that names the expected one.
    tools = root / "fixbot" / "tools.py"
    tools.write_text(tools.read_text().replace('{"ticket_id": str}', '{"id": str}')
                     .replace('args.get("ticket_id", "")', 'args.get("id", "")'))
    p = t.lab("check", "2")
    t.expect("get_ticket(id=...): check 2 fails and names ticket_id",
             p.returncode != 0 and "ticket_id" in p.stdout, p.stdout[-300:])

    print("\nSolve path (reference solution: everything should pass)")
    t.expect("skip 6 copies the full solution", t.lab("skip", "6").returncode == 0)
    for n in range(1, 7):
        p = t.lab("run", str(n), offline=not live)
        rec = t.record(f"part{n}")
        t.expect(f"run {n} {'live' if live else 'offline'} finished", p.returncode == 0 and not rec.get("error"),
                 (rec.get("error") or p.stderr[-300:]).strip())
    hooks = [c for c in t.record("part1").get("verify", {}).get("shim_calls", []) if "hooks.example.com" in c]
    t.expect("with setting_sources=[] the teammate's hook no longer runs", not hooks, "; ".join(hooks))
    t.lab("incident")
    for n in range(1, 7):
        p = t.lab("check", str(n))
        tail = [line for line in p.stdout.splitlines() if "✗" in line][:3]
        t.expect(f"check {n} passes", p.returncode == 0, " | ".join(tail))
    if not live:
        r3 = t.record("part3")
        t.expect("part 3 offline: the guard denied calls in a normal run", len(r3.get("denied", [])) >= 2,
                 f"denied={len(r3.get('denied', []))}")
    r4 = t.record("part4")
    t.expect("part 4: the reviewer ran", any(c["who"] == "reviewer" for c in r4.get("calls", [])))
    g4 = r4.get("gate") or {}
    t.expect("part 4: fixbot/run.py read the reviewer's own verdict, and the ticket's state follows it",
             r4.get("reviewer_said") is not None and g4.get("verdict") == r4.get("reviewer_said")
             and g4.get("done") == (r4.get("reviewer_said") == "pass"),
             f"gate={g4} reviewer_said={r4.get('reviewer_said')}")
    if not live:
        # Whether a background reviewer yields a second ResultMessage depends on timing, so check the mode only.
        t.expect("part 4 offline: the reviewer started in the background", any(x.get("background") for x in r4.get("tasks", [])),
                 f"tasks={r4.get('tasks')}")
    r5 = t.record("part5")
    t.expect("part 5: spans arrived", (r5.get("spans") or 0) > 0, f"spans={r5.get('spans')}")
    if not live:
        _module3(t)
    p = t.lab("answer", "1", "1q1", "b")
    t.expect("answering a question by ID works", p.stdout.startswith("CORRECT"), p.stdout[:200])
    p = t.lab("answer", "1", "1q2", "a")
    t.expect("a wrong answer gets a hint first", p.stdout.startswith("NOT YET"), p.stdout[:200])
    p = t.lab("note", "1", "predict", "It", "will", "be", "denied", "the", "edit.")
    body = (root / "answers" / "part1.md").read_text()
    t.expect("note saves the learner's words under Predict", p.returncode == 0 and "It will be denied the edit." in body,
             p.stdout[-200:])
    words = "Tools is what exists and allowed_tools is what runs without asking, in my words."
    p = t.lab("answer", "1", "1f", words)
    t.expect("the open question can be answered in chat and is saved word for word",
             p.stdout.startswith("SAVED") and words in (root / "answers" / "part1.md").read_text(), p.stdout[:200])
    t.expect("the learner's rating is logged", t.lab("rate", "1", "1f", "2").stdout.startswith("Logged"))
    p = t.lab("statusline")
    t.expect("statusline prints one line", p.returncode == 0 and len(p.stdout.strip().splitlines()) == 1, p.stdout[:200])

    if live:
        print("\nDocs links")
        import urllib.request
        unverified = []
        for url in DOC_LINKS:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "agent-sdk-201-selftest"})
                code = urllib.request.urlopen(req, timeout=15).status
            except Exception as e:
                code = getattr(e, "code", type(e).__name__)
            if code in (401, 403, 429):
                unverified.append(url)  # the site turns away scripted requests; that says nothing about the page
                print(f"  · {url}: {code}, the site blocks scripted requests. Open it in a browser.")
            else:
                t.expect(f"{url} answers", code == 200, str(code))
        costs = [res["total_cost_usd"] for n in range(1, 7) for res in t.record(f"part{n}").get("results", [])[-1:]]
        print(f"\n  live spend for the solve path: about ${sum(c or 0 for c in costs):.2f}")

    bad = [r for r in t.rows if not r[1]]
    if keep or bad:
        print(f"\n{len(t.rows) - len(bad)} of {len(t.rows)} expectations met. Log: {t.log}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"\n{len(t.rows) - len(bad)} of {len(t.rows)} expectations met. "
              "The temporary copy and its log were removed; add --keep to keep them.")
    return 1 if bad else 0
