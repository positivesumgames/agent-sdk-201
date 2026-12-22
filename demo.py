"""Replay the workshop without modifying learner files or using API credentials."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
INPUTS = ("fixbot", "_lab", "workspace_template", "teammate", "solutions",
          "suite", "lab.py", "tickets.json")
EXPECTED = {"m3-06", "m3-08", "m3-11", "m3-y1"}


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


def check_rows(rows, broken=False):
    ids = [r["id"] for r in rows]
    failed = {r["id"] for r in rows if not r["ok"]}
    require(len(set(ids)) == len(ids) == 27, f"Expected 27 distinct cases, got {ids}")
    require(failed == (EXPECTED if broken else set()), f"Unexpected failures: {sorted(failed)}")
    return set(ids)


def replay(root, full):
    for name in INPUTS:
        src = ROOT / name
        if src.is_dir():
            shutil.copytree(src, root / name, ignore=shutil.ignore_patterns("__pycache__", "yours.json"))
        else:
            shutil.copyfile(src, root / name)
    (root / "answers").mkdir()
    for n in range(1, 9):
        (root / f"answers/part{n}.md").write_text(f"# Part {n}\n\n## Predict\n\nScripted demo.\n")
    env = {k:os.environ[k] for k in ("PATH","TMPDIR","LANG","LC_ALL") if k in os.environ}
    env.update(HOME=str(root), PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               PATH=str(Path(sys.executable).parent)+os.pathsep+os.defpath+os.pathsep+env.get("PATH",""))

    def run(*args, show=False, words=""):
        proc = subprocess.run([sys.executable, "lab.py", *args], cwd=root, env=env,
                              text=True, input=words, capture_output=True, timeout=300)
        if show or proc.returncode:
            print(proc.stdout, flush=True)
        require(proc.returncode == 0, proc.stderr[-1200:] or f"Failed {args}")
        return proc.stdout

    def record(name):
        return json.loads((root / "runs" / (name + ".json")).read_text())

    print("1. Replay a completed ticket with a scripted model. Costs are simulated.", flush=True)
    starter = (root / "fixbot/guard.py").read_bytes()
    run("skip", "6")
    run("run", "5", "--offline", "--no-predict", show=True)
    result = record("part5")
    require(result["offline"] and not result["error"] and result["verify"]["tests_pass"]
            and result["verify"]["tests_untouched"] and result["gate"]["done"]
            and result["reviewer_said"] == "pass" and result["spans"] > 0,
            "Check failed: expected passing original tests, reviewer approval and spans.")
    if not full:
        return
    print("2. Replay the same 13 requests before and after repairing the guard.", flush=True)
    guard = root / "fixbot/guard.py"
    fixed = guard.read_bytes()
    for code, expected in [(starter, [6, 10, 11]), (fixed, [])]:
        guard.write_bytes(code)
        run("incident", "--no-predict")
        rows = record("incident")["rows"]
        failed = [i for i, row in enumerate(rows, 1) if not row["ok"]]
        print("Incident failures:", failed)
        require(len(rows) == 13 and failed == expected, "Unexpected incident results")
    run("expect", "m3-y1", "block", "-", words="The task requires no network access.\n")
    print("3. Compare the reference and teammate implementations.", flush=True)
    run("suite", show=True)
    ids = check_rows(record("suite")["rows"])
    run("pr", show=True)
    require(ids == check_rows(record("pr-results")["rows"], True), "PR changed the case set")
    progress = json.loads((root / ".lab/progress.json").read_text())
    event = next(e for e in reversed(progress["parts"]["3"]["events"]) if e["event"] == "pr")
    require(set(event["failed"]) == EXPECTED and len(event["failed"]) == 4, "Wrong PR regressions")
    require(ids == check_rows(record("suite")["rows"]), "PR changed reference results")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="also check the incident and teammate change")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fixbot-replay-") as folder:
        replay(Path(folder), args.full)
