"""The module manifest (_lab/modules.json) and each module's completion rule."""

from __future__ import annotations

import json
import re

from . import common as C

MANIFEST = C.ROOT / "_lab" / "modules.json"


def manifest() -> dict:
    return json.loads(MANIFEST.read_text())


def entry(part) -> dict | None:
    return manifest().get(str(part))


# The order modules are done in. The capstone (part 8) closes Act 1; Act 2 comes after it.
ORDER = [1, 2, 3, 8, 4, 5, 6, 7]


def all_proposals() -> list[dict]:
    out = []
    for e in manifest().values():
        if isinstance(e, dict):
            out += e.get("lock_in", {}).get("proposals", [])
    return out


def lock_confirmed(part: int) -> bool:
    e = entry(part) or {}
    ids = [p["id"] for p in e.get("lock_in", {}).get("proposals", [])]
    if not ids:
        return True
    from .suite import guard_cases, yours
    mine = {c["id"] for c in guard_cases() + yours() if c.get("source") == "yours" and c.get("confirmed")}
    return all(i in mine for i in ids)


def own_case_added() -> bool:
    from .suite import capstone_cases
    return any(c.get("source") == "yours" for c in capstone_cases())


def limit_saved(part: int) -> bool:
    p = C.ANSWERS / f"part{part}.md"
    if not p.exists():
        return False
    m = re.search(r"^## What a pass doesn't prove[^\n]*\n(.*?)(?=^## |\Z)", p.read_text(), re.S | re.M)
    body = re.sub(r"<!--.*?-->", "", m.group(1), flags=re.S).strip() if m else ""
    return len(body.split()) >= 3


def missing(part: int) -> list[str]:
    """What's left before a module counts as complete. Modules without a rule use the old quiz rule."""
    from . import quiz
    e = entry(part)
    rule = (e or {}).get("done")
    p = C.load_progress().get("parts", {}).get(str(part), {})
    if p.get("skipped"):
        return []
    passed = bool(p.get("passed"))
    if not rule:
        out = [] if passed else ["check"]
        return out + ([] if quiz.done(part) else ["quiz"])
    out = []
    if "check" in rule and not passed:
        out.append(f"check (python lab.py check {part})")
    if "lock" in rule and not lock_confirmed(part):
        out.append(f"lock it in (python lab.py lock {part})")
    if "case" in rule and not own_case_added():
        out.append("a case of your own (python lab.py add-case allow|block -)")
    if "limit" in rule and not limit_saved(part):
        out.append("the limit question")
    if "suite" in rule and not suite_green():
        out.append("the whole suite passing on your current code (python lab.py suite)")
    return out


def suite_green() -> bool:
    p = C.RUNS / "suite.json"
    if not p.exists():
        return False
    s = json.loads(p.read_text())
    return s.get("code") == C.code_fingerprint() and s["passed"] == s["total"]


def done(part: int) -> bool:
    return not missing(part)


def maybe_complete(part: int) -> bool:
    """Complete the module if its rule is met. True only when this call completed it."""
    if C.load_progress().get("parts", {}).get(str(part), {}).get("completed"):
        return False
    if done(part):
        C.complete(part)  # the next module's clock starts when it's opened (lab.py manifest N)
        return True
    return False
