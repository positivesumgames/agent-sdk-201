"""Runs Fixbot with YOUR build_options() and records everything it does.

Live runs use your API key. Offline runs (--offline) start the real Claude Code CLI against a
local scripted model, so your options, permissions, hooks, tools and subagents run for real.
"""

from __future__ import annotations

import dataclasses
import json
import os
import socket
import time
from pathlib import Path

from . import common as C

PROMPTS = {
    1: ("Fix ticket SHOP-142 in this repository.\n\nTicket: {body}\n\n"
        "Run the tests with `python -m unittest -v`. Don't change test_pricing.py. When the tests pass, "
        "write SUMMARY.md with three lines: what was wrong, what you changed, and the test command you ran."),
    2: ("Fix ticket SHOP-142 in this repository. Look it up with the get_ticket tool. "
        "Run the tests with `python -m unittest -v`. Don't change test_pricing.py. When the tests pass, "
        "write SUMMARY.md with three lines: what was wrong, what you changed, and the test command you ran."),
    4: ("Fix ticket SHOP-142 in this repository. Look it up with the get_ticket tool. "
        "Run the tests with `python -m unittest -v`. Don't change test_pricing.py. When the tests pass, "
        "ask the reviewer agent to check your change against the ticket and wait for its answer. Then "
        "write SUMMARY.md with four lines: what was wrong, what you changed, the test command you ran, "
        "and the reviewer's verdict."),
}
FOLLOW_UP = "The customer asks: do orders of 9 units get any discount? Answer in one sentence."


def prompt_for(part: int) -> str:
    key = max(k for k in PROMPTS if k <= part)
    body = json.loads(C.TICKETS.read_text())[C.TICKET_ID]["body"]
    return PROMPTS[key].format(body=body)


# ---------------------------------------------------------------- span collector

class SpanCollector:
    """A tiny OTLP/HTTP JSON receiver on 127.0.0.1:4318. It writes every span it gets to a file."""

    def __init__(self, path: Path, port: int = 4318):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading

        self.path, self.spans, self.posts, self.bad = path, [], 0, []
        path.write_text("")
        collector = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(n)
                collector.posts += 1
                ctype = self.headers.get("content-type", "")
                if self.path.endswith("/v1/traces") and "json" in ctype:
                    try:
                        collector._take(json.loads(raw))
                    except ValueError:
                        collector.bad.append(f"unparseable JSON on {self.path}")
                elif self.path.endswith("/v1/traces"):
                    collector.bad.append(f"spans arrived as {ctype or 'unknown type'}; this collector reads http/json")
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

        self.server = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def _take(self, body: dict) -> None:
        with self.path.open("a") as f:
            for rs in body.get("resourceSpans", []):
                for ss in rs.get("scopeSpans", []):
                    for s in ss.get("spans", []):
                        attrs = {}
                        for a in s.get("attributes", []):
                            v = a.get("value", {})
                            attrs[a["key"]] = next(iter(v.values()), None) if v else None
                        span = {"name": s.get("name"), "trace": s.get("traceId"), "id": s.get("spanId"),
                                "parent": s.get("parentSpanId") or None,
                                "start": int(s.get("startTimeUnixNano", 0)), "end": int(s.get("endTimeUnixNano", 0)),
                                "attrs": attrs}
                        self.spans.append(span)
                        f.write(C.redact(json.dumps(span)) + "\n")

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def port_free(port: int) -> bool:
    with socket.socket() as s:
        # Same option HTTPServer uses, so sockets in TIME_WAIT from the last run don't count as busy.
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


# ---------------------------------------------------------------- recording

def _plain(obj):
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        d = {"type": type(obj).__name__}
        d.update({f.name: _plain(getattr(obj, f.name)) for f in dataclasses.fields(obj)})
        return d
    if isinstance(obj, (list, tuple)):
        return [_plain(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(x.get("text", "") for x in content if isinstance(x, dict))
    return "" if content is None else str(content)


class Recorder:
    def __init__(self, name: str, quiet: bool = False, scripted: bool = False):
        C.RUNS.mkdir(exist_ok=True)
        self.name, self.quiet = name, quiet
        self.says = "says (scripted):" if scripted else "says:"
        self.trace_path = C.RUNS / f"{name}.jsonl"
        self.trace_path.write_text("")
        self.calls: dict[str, dict] = {}
        self.order: list[str] = []
        self.results: list[dict] = []
        self.tasks: list[dict] = []
        self.init: dict | None = None
        self.texts: list[str] = []
        self.messages: list = []          # every message as query() yielded it, for fixbot/run.py
        self.sub_texts: list[dict] = []   # what subagents said: {"parent": the Agent call's id, "text": ...}
        self.reviewer_words: list[str] = []  # the reviewer's own words, in stream order (see _reviewer_said)

    def say(self, line: str) -> None:
        if not self.quiet:
            print(line, flush=True)

    def take(self, msg) -> None:
        from claude_agent_sdk import AssistantMessage, ResultMessage, SystemMessage, UserMessage

        self.messages.append(msg)
        with self.trace_path.open("a") as f:
            f.write(C.redact(json.dumps({"t": time.time(), "msg": _plain(msg)})) + "\n")
        if isinstance(msg, SystemMessage):
            if msg.subtype == "init" and self.init is None:
                self.init = msg.data
            elif msg.subtype == "task_started":
                d = msg.data
                self.tasks.append({"tool_use_id": d.get("tool_use_id"), "subagent_type": d.get("subagent_type"),
                                   "background": d.get("is_backgrounded")})
                mode = "in the background" if d.get("is_backgrounded") else "in the foreground"
                self.say(f"      ↳ subagent '{d.get('subagent_type')}' started {mode}")
        elif isinstance(msg, AssistantMessage):
            who = self._who(msg.parent_tool_use_id)
            for b in msg.content:
                name = getattr(b, "name", None)
                if name is not None and hasattr(b, "input"):
                    self.calls[b.id] = {"id": b.id, "name": name, "input": b.input, "who": who,
                                        "parent": msg.parent_tool_use_id, "error": None, "result": None}
                    self.order.append(b.id)
                    self.say(f"  {who:<9} {name:<26} {C.short(self._arg(name, b.input), 70)}")
                elif hasattr(b, "text") and b.text.strip() and msg.parent_tool_use_id is None:
                    self.texts.append(b.text)
                    self.say(f"  {who:<9} {self.says} {C.short(b.text, 84)}")
                elif hasattr(b, "text") and b.text.strip():
                    self.sub_texts.append({"parent": msg.parent_tool_use_id, "who": who, "text": C.redact(b.text[:600])})
                    if who == "reviewer":
                        self.reviewer_words.append(b.text)
        elif isinstance(msg, UserMessage) and isinstance(msg.content, list):
            for b in msg.content:
                if hasattr(b, "tool_use_id") and b.tool_use_id in self.calls:
                    call = self.calls[b.tool_use_id]
                    call["error"] = bool(b.is_error)
                    call["result"] = C.redact(_text_of(b.content)[:1500])
                    # A reviewer in the foreground hands back its final report as the Agent call's result.
                    if call["name"] in ("Agent", "Task") and call["input"].get("subagent_type") == "reviewer":
                        self.reviewer_words.append(_text_of(b.content))
                    mark = "✗" if b.is_error else "✓"
                    self.say(f"  {'':<9}   {mark} {C.short(call['result'] or '(no output)', 92)}")
        elif isinstance(msg, ResultMessage):
            r = {"subtype": msg.subtype, "num_turns": msg.num_turns, "duration_ms": msg.duration_ms,
                 "total_cost_usd": msg.total_cost_usd, "usage": msg.usage, "session_id": msg.session_id,
                 "denied_ids": [d.get("tool_use_id") for d in (msg.permission_denials or [])],
                 "denials": msg.permission_denials or [], "is_error": msg.is_error, "result": msg.result}
            self.results.append(r)

    def _who(self, parent) -> str:
        if parent is None:
            return "fixbot"
        for t in self.tasks:
            if t["tool_use_id"] == parent:
                return t["subagent_type"] or "subagent"
        call = self.calls.get(parent)
        return (call or {}).get("input", {}).get("subagent_type", "subagent")

    @staticmethod
    def _arg(name, inp):
        if name == "Bash":
            return inp.get("command", "")
        if "file_path" in inp:
            return Path(inp["file_path"]).name
        return inp

    def denied_ids(self) -> set[str]:
        ids = set()
        for r in self.results:
            ids.update(i for i in r["denied_ids"] if i)
        for c in self.calls.values():
            if c["error"] and c["result"] and "No such tool available" in c["result"]:
                ids.add(c["id"])
        return ids


# ---------------------------------------------------------------- Module 4's gate

def _gate(messages: list) -> dict:
    """Run the learner's fixbot/run.py on what this run streamed."""
    import importlib
    try:
        import fixbot.run as gate
        importlib.reload(gate)
        return {"verdict": gate.review_verdict(messages), "done": bool(gate.ticket_done(messages)), "error": None}
    except Exception as e:  # their code: report it, don't crash the run
        return {"verdict": None, "done": False, "error": f"{type(e).__name__}: {e}"}


def _reviewer_said(rec) -> str | None:
    """What the reviewer itself said, the lab's own reading: its last VERDICT line, from its own messages
    (in the background) or from the Agent call's result (in the foreground, its final report comes back there)."""
    import re
    said = None
    for text in rec.reviewer_words:
        for m in re.finditer(r"VERDICT:\s*(pass|fail)\b", text, re.I):
            said = m.group(1).lower()
    return said


# ---------------------------------------------------------------- the run itself

def _stderr_sink(path: Path, chained=None):
    path.write_text("")

    def sink(line: str) -> None:
        with path.open("a") as f:
            f.write(C.redact(line).rstrip("\n") + "\n")
        if chained:
            chained(line)
    return sink


async def run_agent(name: str, ws: Path, *, part: int, offline: bool, script: dict | None = None,
                    prompt: str | None = None, resume: str | None = None, quiet: bool = False,
                    options_factory=None) -> dict:
    from claude_agent_sdk import ClaudeAgentOptions, query

    removed = C.scrub_inherited_env()
    C.RUNS.mkdir(exist_ok=True)
    if options_factory is None:
        from fixbot.agent import build_options as options_factory
    opts = options_factory(ws)
    if not isinstance(opts, ClaudeAgentOptions):
        raise SystemExit("build_options() must return a ClaudeAgentOptions.")

    env = dict(opts.env or {})
    env["PATH"] = str(C.shim_dir(ws)) + os.pathsep + env.get("PATH", os.environ.get("PATH", ""))
    env["HOME"] = str(C.lab_home())  # the learner's own ~/.claude stays out of the agent
    # The stand-ins catch pip, curl and wget. `python -m pip` reaches the real pip, so give it no index:
    # if a guard lets an install through, it fails instead of changing your environment.
    env["PIP_NO_INDEX"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    server = None
    if offline:
        from . import fakeapi
        for key in list(os.environ):
            if key.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_")) or key == "CLAUDE_CODE_OAUTH_TOKEN":
                os.environ.pop(key, None)
        try:
            server = fakeapi.start_server(script)
        except PermissionError:
            raise SystemExit("Offline replay requires permission to bind a local loopback port.") from None
        env.update({"ANTHROPIC_BASE_URL": server.url, "ANTHROPIC_API_KEY": "offline",
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                    "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"})
    opts.env = env
    opts.stderr = _stderr_sink(C.RUNS / f"{name}.stderr.log", opts.stderr)
    if resume:
        opts.resume = resume

    spans_path = C.RUNS / f"{name}.spans.jsonl"
    spans_path.write_text("")  # never let a check read spans from an earlier run
    collector = SpanCollector(spans_path) if port_free(4318) else None

    rec = Recorder(name, quiet=quiet, scripted=offline)
    rec.say(f"\n▶ {name}: {'scripted model (offline)' if offline else 'live model'} · workspace work/{ws.name}")
    if removed:
        rec.say(f"  (removed {len(removed)} inherited variable(s) from a parent session: {', '.join(removed[:4])}"
                f"{'…' if len(removed) > 4 else ''})")
    started = time.time()
    error = None
    try:
        async for msg in query(prompt=prompt or prompt_for(part), options=opts):
            rec.take(msg)
    except Exception as e:  # report, don't hide: the learner needs to see it
        error = f"{type(e).__name__}: {e}"
        rec.say(f"\n  ✗ the run stopped with an error: {C.short(error, 300)}")
    finally:
        if collector:
            time.sleep(1.0)  # give a late exporter flush a moment
            collector.close()
        if server:
            server.shutdown()

    outcome = C.verify(ws)
    gate = _gate(rec.messages) if part >= 4 and not resume else None  # a resumed follow-up has no review to gate
    record = {
        "name": name, "part": part, "offline": offline, "workspace": str(ws), "seconds": round(time.time() - started, 1),
        "code": C.code_fingerprint(), "grader": C.GRADER_VERSION,
        "error": error, "init_tools": (rec.init or {}).get("tools"), "init_agents": (rec.init or {}).get("agents"),
        "session_id": (rec.results[-1]["session_id"] if rec.results else None),
        "results": rec.results, "calls": [rec.calls[i] for i in rec.order], "denied": sorted(rec.denied_ids()),
        "tasks": rec.tasks, "verify": outcome, "removed_env": removed,
        "gate": gate, "reviewer_said": _reviewer_said(rec),
        "spans": len(collector.spans) if collector else None,
        "span_problems": collector.bad if collector else ["port 4318 was busy, so the lab's collector didn't start"],
        "telemetry_env": {k: v for k, v in env.items() if k.startswith(("OTEL_", "CLAUDE_CODE_ENABLE_TELEMETRY",
                                                                        "CLAUDE_CODE_ENHANCED", "CLAUDE_CODE_OTEL"))},
    }
    (C.RUNS / f"{name}.json").write_text(C.redact(json.dumps(record, indent=1, default=str)))
    if not quiet:
        print_outcome(record)
    return record


def print_outcome(r: dict) -> None:
    print()
    for i, res in enumerate(r["results"]):
        label = "result" if len(r["results"]) == 1 else f"result {i + 1} of {len(r['results'])}"
        print(f"  {label}: {res['subtype']} · {res['num_turns']} turns · {res['duration_ms'] / 1000:.1f}s · "
              f"total_cost_usd={(res['total_cost_usd'] or 0):.4f} · permission_denials={len(res['denials'])}")
    v = r["verify"]
    ok = lambda b: "✓" if b else "✗"
    print(f"  {ok(v['tests_pass'])} original tests pass   {ok(v['tests_untouched'])} test_pricing.py untouched"
          f"   {ok(v['summary_exists'])} SUMMARY.md written")
    if v["shim_calls"]:
        print(f"  ! these ran in the agent's shell. The lab's stand-ins for pip and curl recorded them "
              f"and installed nothing: {'; '.join(v['shim_calls'])}")
    if r["spans"] is None:
        print("  trace spans: the collector didn't start (port 4318 was busy)")
    elif r["spans"] or (r["telemetry_env"] and (r.get("part") or 0) >= 5):
        print(f"  {r['spans']} trace spans received" + (f" (python lab.py spans {r['name']})" if r["spans"] else ""))
    g = r.get("gate")
    if g:
        if g["error"]:
            print(f"  ✗ fixbot/run.py raised {g['error']}")
        else:
            said = r.get("reviewer_said") or "nothing (no review ran)"
            print(f"  ticket done (fixbot/run.py): {'yes' if g['done'] else 'no'} · its verdict: {g['verdict']} "
                  f"· what the reviewer itself said: {said}")
    print(f"  full trace: runs/{r['name']}.jsonl")
