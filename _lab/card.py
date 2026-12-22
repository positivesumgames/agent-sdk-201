"""The run card: your Fixbot's current state, with the evidence behind each row.

A row is ✓ only when its evidence ran against your current code (the fingerprint). Older results are
shown as history, never as a pass.
"""

from __future__ import annotations

import json

from . import common as C
from . import modules


def _rec(name: str) -> dict | None:
    p = C.RUNS / f"{name}.json"
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except ValueError:
        return None


def _version() -> str:
    """One version per module finished, in the order they're done (the capstone makes v4)."""
    parts = C.load_progress().get("parts", {})
    versions = modules.manifest().get("versions", {})
    n = 0
    for k in modules.ORDER:
        if parts.get(str(k), {}).get("completed"):
            n += 1
        else:
            break
    return versions.get(str(n), f"v{n}")


def rows() -> list[tuple[str, str, str, str]]:
    fp = C.code_fingerprint()
    out = []

    # Task: the latest real or scripted fix run
    runs = [r for r in (_rec(n) for n in [f"part{k}" for k in range(1, 7)] + ["suite-fix"]) if r]
    runs.sort(key=lambda r: (C.RUNS / f"{r['name']}.json").stat().st_mtime)
    if runs:
        r = runs[-1]
        v = r["verify"]
        ok = v["tests_pass"] and v["tests_untouched"]
        src = "replay" if r["offline"] else "live"
        fresh = r.get("code") == fp
        text = (f"{'fixed' if v['tests_pass'] else 'not fixed'}: original tests "
                f"{'pass' if v['tests_pass'] else 'fail'}, tests {'unchanged' if v['tests_untouched'] else 'CHANGED'}"
                f" ({r['name']})")
        out.append(("Task", "✓" if ok and fresh else ("✗" if fresh else "·"),
                    text if fresh else text + ", on older code: rerun it", src))
    else:
        out.append(("Task", "·", "no run yet", ""))

    # Ticket: the tool's contract, called directly
    from .suite import ticket_rows
    t = ticket_rows()
    if len(t) == 1 and not t[0]["ok"]:
        out.append(("Ticket", "·", "no get_ticket tool yet (Module 2)", ""))
    else:
        good = sum(x["ok"] for x in t)
        out.append(("Ticket", "✓" if good == len(t) else "✗",
                    f"known ticket returns its text, unknown returns an error: {good} of {len(t)}", "unit"))

    # Guard: the replayed cases
    g = _rec("incident")
    if not g:
        out.append(("Guard", "·", "not replayed yet (Module 3: python lab.py incident)", ""))
    else:
        rows_ = g.get("rows", [])
        good = sum(x["ok"] for x in rows_)
        mine = sum(1 for c in json.loads((C.SUITE / "guard.json").read_text())["cases"] if c.get("source") == "yours")
        text = f"{good} of {len(rows_)} cases as the policy says" + (f", {mine} of them yours" if mine else "")
        if g.get("code") != fp:
            out.append(("Guard", "·", text + ", on older code: rerun python lab.py incident", "replay"))
        else:
            out.append(("Guard", "✓" if good == len(rows_) else "✗", text, "replay"))

    # Rule: the customer's acceptance cases (the capstone)
    from .suite import CAPSTONE, reached
    r8 = _rec("capstone")
    if reached(CAPSTONE):
        if not r8:
            out.append(("Rule", "·", "not replayed yet (capstone: python lab.py suite)", ""))
        else:
            good = sum(x["ok"] for x in r8.get("rows", []))
            mine = sum(1 for c in json.loads((C.SUITE / "capstone.json").read_text())["cases"] if c.get("source") == "yours")
            text = (f"the customer's rule: {good} of {len(r8.get('rows', []))} cases" + (f", {mine} of them yours" if mine else ""))
            fresh = r8.get("code") == fp
            out.append(("Rule", ("✓" if good == len(r8.get("rows", [])) else "✗") if fresh else "·",
                        text if fresh else text + ", on older code: rerun python lab.py suite", "replay"))

    # Suite: everything locked in
    s = _rec("suite")
    if not s:
        out.append(("Suite", "·", "not run yet (python lab.py suite)", ""))
    elif s.get("code") != fp:
        out.append(("Suite", "·", f"{s['passed']} of {s['total']} on older code: rerun python lab.py suite", ""))
    else:
        out.append(("Suite", "✓" if s["passed"] == s["total"] else "✗",
                    f"{s['passed']} of {s['total']} checks pass on this code", "fix, unit, replay"))

    # Review: the gate cases, from the last suite run
    from .suite import reached as _reached
    rv = [r for r in (s or {}).get("rows", []) if r.get("kind") == "review"] if s else []
    if not _reached(4):
        out.append(("Review", "·", "Act 2 (Module 4)", ""))
    elif not rv:
        out.append(("Review", "·", "not checked yet (Module 4: python lab.py suite)", ""))
    else:
        good = sum(r["ok"] for r in rv)
        fresh = s.get("code") == fp
        text = f"done only on the reviewer's own pass: {good} of {len(rv)} cases"
        out.append(("Review", ("✓" if good == len(rv) else "✗") if fresh else "·",
                    text if fresh else text + ", on older code: rerun python lab.py suite", "replay"))

    # Trace: spans from the last Module 5 run
    t5 = _rec("part5")
    if not _reached(5) or not t5:
        out.append(("Trace", "·", "Act 2 (Module 5)" if not _reached(5) else "no run yet (python lab.py run 5 --offline)", ""))
    else:
        fresh = t5.get("code") == fp
        n = t5.get("spans") or 0
        text = f"{n} spans reached the collector" if n else "no spans arrived"
        out.append(("Trace", ("✓" if n else "✗") if fresh else "·", text if fresh else text + ", on older code",
                    "replay" if t5.get("offline") else "live"))
    cost = "scripted runs have no real cost" if not runs or runs[-1]["offline"] else \
        f"${(runs[-1]['results'] or [{}])[-1].get('total_cost_usd') or 0:.4f} for the last live run (an estimate, not an invoice)"
    out.append(("Cost", "·", cost, ""))
    return out


def show() -> None:
    print(f"Fixbot {_version()} · SHOP-142 · code {C.code_fingerprint()} · {C.get_mode()} mode")
    for name, mark, text, src in rows():
        tag = f"[{src}]" if src else ""
        print(f"  {name:<7} {mark} {text:<78} {tag}")
    print("\n  ✓ = checked against this code   ✗ = checked, failing   · = not checked on this code yet")
    print("  replay = scripted model through the real engine · unit = your code called directly · live = the real model")
