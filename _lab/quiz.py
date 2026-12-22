"""Questions with a hint before the answer, and a harder follow-up after each part.

The bank lives in solutions/quiz.json, which Claude Code is configured not to read. Wrong once: you
get a hint and another try. Wrong twice: you get the explanation. Results go to .lab/progress.json,
so a lab author can see which questions people miss.
"""

from __future__ import annotations

import json
import re
import sys
import time

from . import common as C

BANK = C.SOLUTIONS / "quiz.json"
HINTS = C.SOLUTIONS / "hints.json"


def bank() -> dict:
    return json.loads(BANK.read_text())


def _qs(part: int, kind: str) -> list[dict]:
    return bank().get(str(part), {}).get(kind, [])


def _state() -> dict:
    return C.load_progress()


def _log(part: int, entry: dict) -> None:
    data = _state()
    p = data.setdefault("parts", {}).setdefault(str(part), {"events": []})
    p.setdefault("started", time.time())
    p.setdefault("answers", {}).setdefault(entry["qid"], []).append({"t": time.time(), **entry})
    data.setdefault("lab_started", time.time())
    C.save_progress(data)


def _attempts(part: int, qid: str) -> list[dict]:
    return _state().get("parts", {}).get(str(part), {}).get("answers", {}).get(qid, [])


def finished(part: int, qid: str) -> bool:
    return any(a.get("final") for a in _attempts(part, qid))


def done(part: int) -> bool:
    b = bank().get(str(part), {})
    ids = [q["id"] for q in b.get("quiz", [])] + ([b["followup"]["id"]] if b.get("followup") else [])
    return bool(ids) and all(finished(part, i) for i in ids)


def diagnosed(part: int) -> bool:
    ids = [q["id"] for q in bank().get(str(part), {}).get("diagnose", [])]
    return all(finished(part, i) for i in ids)


def mastery(part: int) -> dict:
    """How each multiple-choice question was finally answered: first try, after the hint, or revealed."""
    b = bank().get(str(part), {})
    out = {"first try": 0, "after a hint": 0, "revealed": 0}
    for q in b.get("diagnose", []) + b.get("quiz", []):
        tries = [a for a in _attempts(part, q["id"]) if "result" in a]
        if not tries or not any(a.get("final") for a in tries):
            continue
        last = [a for a in tries if a.get("final")][0]
        if last["result"] == "revealed":
            out["revealed"] += 1
        elif last.get("try", 1) == 1:
            out["first try"] += 1
        else:
            out["after a hint"] += 1
    return out


def left(part: int) -> str:
    b = bank().get(str(part), {})
    if any(not finished(part, q["id"]) for q in b.get("quiz", [])):
        return "quiz"
    return "open question"


def _ask_choice(q: dict) -> str:
    keys = list(q["options"])
    while True:
        raw = input(f"  your answer ({'/'.join(keys)}): ").strip().lower()
        if raw in keys:
            return raw
        print(f"  type one of {', '.join(keys)}")


def _print_q(n: int, q: dict) -> None:
    print(f"\n{n}. {q['q']}")
    for k, v in q["options"].items():
        print(f"   {k}) {v}")


def _grade(part: int, q: dict, choice: str) -> dict:
    """One attempt. Returns what to tell the learner."""
    prior = [a for a in _attempts(part, q["id"]) if not a.get("final")]
    tries = len(prior) + 1
    right = choice == q["answer"]
    if right:
        out = {"result": "correct", "say": q["why"]}
    elif tries == 1:
        out = {"result": "hint", "say": (q.get("wrong", {}).get(choice, "") + " Hint: " + q["hint"]).strip()}
    else:
        out = {"result": "revealed",
               "say": f"The answer is {q['answer']}) {q['options'][q['answer']].rstrip('.')}. {q['why']}"}
    final = out["result"] in ("correct", "revealed")
    _log(part, {"qid": q["id"], "choice": choice, "try": tries, "result": out["result"], "final": final})
    return out


def _mcq(part: int, n: int, q: dict) -> None:
    _print_q(n, q)
    for _ in range(2):
        out = _grade(part, q, _ask_choice(q))
        if out["result"] == "correct":
            print(f"  ✓ Right. {out['say']}")
            return
        if out["result"] == "hint":
            print(f"  Not quite. {out['say']}")
            continue
        print(f"  ✗ {out['say']}")
        return


def _followup(part: int, f: dict) -> None:
    print(f"\nFollow-up. {f['q']}")
    print("  Write your answer: a few sentences, then an empty line to finish.")
    lines = []
    while True:
        line = input("  > ")
        if not line.strip():
            if lines:
                break
            continue
        lines.append(line)
    text = " ".join(lines).strip()
    _save_followup(part, f["q"], text)
    print("\n  A strong answer covers:")
    for s in f["strong"]:
        print(f"   - {s}")
    rating = ""
    while rating not in ("1", "2", "3"):
        rating = input("  How did yours do? 1 = covered it, 2 = partly, 3 = missed it: ").strip()
    _log(part, {"qid": f["id"], "rating": int(rating), "words": len(text.split()), "final": True})
    print(f"  Saved to answers/part{part}.md.")


def _save_followup(part: int, question: str, text: str) -> None:
    p = C.ANSWERS / f"part{part}.md"
    body = p.read_text() if p.exists() else f"# Part {part}\n"
    block = f"## Follow-up\n\n**Q:** {question}\n\n{text}\n"
    if re.search(r"^## Follow-up", body, re.M):
        body = re.sub(r"^## Follow-up.*?(?=^## |\Z)", block + "\n", body, flags=re.S | re.M)
    else:
        body = body.rstrip() + "\n\n" + block
    p.write_text(body)


def run(part: int, kind: str, as_json: bool = False) -> None:
    b = bank().get(str(part))
    if not b:
        sys.exit(f"No questions for part {part}.")
    qs = b.get(kind, [])
    if kind == "diagnose" and not qs:
        print(f"Part {part} has no diagnosis question. Next: python lab.py check {part}")
        return
    if as_json:
        out = [{"id": q["id"], "question": q["q"], "options": q["options"]} for q in qs]
        if kind == "quiz" and b.get("followup") and not finished(part, b["followup"]["id"]):
            out.append({"id": b["followup"]["id"], "question": b["followup"]["q"], "open": True})
        out = [q for q in out if not finished(part, q["id"])]
        print(json.dumps({"part": part, "kind": kind, "questions": out,
                          "how": "Multiple choice: ask each question with its options, submit the learner's pick "
                                 "with `python lab.py answer <part> <id> <letter>` and pass on what it prints. "
                                 "Open question: ask it, let the learner type their answer in the chat, then "
                                 "submit their words exactly as typed with `python lab.py answer <part> <id> "
                                 "\"<their words>\"`. Never write or improve the answer yourself."}, indent=1))
        return
    if not sys.stdin.isatty():
        print(f"This one is interactive. Run it in your own terminal: python lab.py {kind} {part}\n"
              f"(Claude Code can ask the multiple-choice questions instead: python lab.py {kind} {part} --json)")
        return
    title = "What went wrong?" if kind == "diagnose" else "Check your understanding"
    print(f"Part {part} · {title}")
    C.mark(part, kind)
    for n, q in enumerate(qs, 1):
        if kind == "quiz" and finished(part, q["id"]):
            continue
        _mcq(part, n, q)
    if kind == "quiz" and b.get("followup") and not finished(part, b["followup"]["id"]):
        _followup(part, b["followup"])
    if kind == "quiz" and done(part):
        if C.load_progress().get("parts", {}).get(str(part), {}).get("passed"):
            C.complete(part)
        C.start_next(part)
    if kind == "diagnose":
        print(f"\nNow fix it, then: python lab.py check {part}")
    else:
        print(f"\nQuiz for part {part} done." + (f" Next: LAB.md, part {part + 1}." if part < 6 else ""))


def answer(part: int, qid: str, choice: str) -> None:
    b = bank().get(str(part), {})
    f = b.get("followup")
    if f and f["id"] == qid:
        # The open question: save the learner's words exactly as given, then show what a strong answer covers.
        text = choice.strip()
        if len(text.split()) < 3:
            sys.exit("That's very short. Give the answer in a sentence or two, in your own words.")
        _save_followup(part, f["q"], text)
        _log(part, {"qid": qid, "words": len(text.split()), "final": True, "via": "answer"})
        print(f"SAVED to answers/part{part}.md, word for word.\nA strong answer covers:")
        for s in f["strong"]:
            print(f"  - {s}")
        print(f"Ask the learner how theirs did (1 = covered it, 2 = partly, 3 = missed it), then: "
              f"python lab.py rate {part} {qid} <1-3>")
        _maybe_complete(part)
        return
    q = next((q for q in b.get("diagnose", []) + b.get("quiz", []) if q["id"] == qid), None)
    if q is None:
        sys.exit(f"No question {qid} in part {part}.")
    if finished(part, qid):
        print(f"{qid} is already answered.")
        return
    out = _grade(part, q, choice.strip().lower())
    label = {"correct": "CORRECT", "hint": "NOT YET (one more try)", "revealed": "REVEALED"}[out["result"]]
    print(f"{label}: {out['say']}")
    _maybe_complete(part)


def rate(part: int, qid: str, rating: str) -> None:
    if rating not in ("1", "2", "3"):
        sys.exit("Rate 1 (covered it), 2 (partly) or 3 (missed it).")
    _log(part, {"qid": qid, "rating": int(rating), "final": True, "via": "rate"})
    print(f"Logged: {qid} rated {rating}.")
    _maybe_complete(part)


def _maybe_complete(part: int) -> None:
    if done(part):
        if C.load_progress().get("parts", {}).get(str(part), {}).get("passed"):
            C.complete(part)
        C.start_next(part)


def hint(part: int) -> None:
    tiers = json.loads(HINTS.read_text()).get(str(part), [])
    data = _state()
    p = data.setdefault("parts", {}).setdefault(str(part), {"events": []})
    p.setdefault("started", time.time())
    n = p.get("hints", 0)
    if n >= len(tiers):
        print(f"That was the last hint for part {part}. `python lab.py skip {part}` copies the reference solution in.")
        return
    p["hints"] = n + 1
    C.save_progress(data)
    print(f"Hint {n + 1} of {len(tiers)} for part {part}: {tiers[n]}")
