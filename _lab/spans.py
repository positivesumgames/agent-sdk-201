"""Print the span tree the lab's collector saved during a run."""

from __future__ import annotations

import json
from collections import defaultdict

from . import common as C

SHOW = ("tool_name", "model", "gen_ai.request.model", "decision", "source", "subagent_type", "agent_type")


def load(name: str) -> list[dict]:
    p = C.RUNS / f"{name}.spans.jsonl"
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def show(name: str) -> None:
    spans = load(name)
    if not spans:
        print(f"No spans saved for run '{name}'. Did the collector receive any? See runs/{name}.json → spans.")
        return
    ids = {s["id"] for s in spans}
    kids = defaultdict(list)
    roots = []
    for s in sorted(spans, key=lambda s: s["start"]):
        (kids[s["parent"]] if s["parent"] in ids else roots).append(s)

    def line(s, depth):
        ms = (s["end"] - s["start"]) / 1e6
        extra = " ".join(f"{k}={s['attrs'][k]}" for k in SHOW if s["attrs"].get(k) not in (None, ""))
        print(f"{'  ' * depth}- {s['name']}  [{ms:,.0f} ms] {extra}")
        for k in kids[s["id"]]:
            line(k, depth + 1)

    print(f"Spans from run '{name}' ({len(spans)} spans)\n")
    for r in roots:
        line(r, 0)
    tools = [s for s in spans if s["name"] == "claude_code.tool"]
    llm = [s for s in spans if s["name"] == "claude_code.llm_request"]
    if tools or llm:
        print()
        total = lambda xs: sum((s["end"] - s["start"]) / 1e6 for s in xs)
        print(f"model requests: {len(llm)}, {total(llm) / 1000:.1f}s in total · tool calls: {len(tools)}, "
              f"{total(tools) / 1000:.1f}s in total")
        slow = sorted(tools, key=lambda s: s["end"] - s["start"], reverse=True)[:3]
        if slow:
            print("slowest tool calls: " + ", ".join(
                f"{s['attrs'].get('tool_name', '?')} {(s['end'] - s['start']) / 1e6:,.0f} ms" for s in slow))
    print(f"\nRaw spans with every attribute: runs/{name}.spans.jsonl")
