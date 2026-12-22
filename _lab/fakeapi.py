#!/usr/bin/env python3
"""Scripted fake of the Anthropic Messages API, good enough for the real Claude Code CLI.

Stdlib only. Run standalone:
    python fake_messages_api.py --script script.json --port 8765 --log requests.jsonl [--dump-dir dumps/]
or in-process (tests):
    from fake_messages_api import start_server
    srv = start_server(script_dict_or_path, log_path=..., dump_dir=...)
    srv.url  -> "http://127.0.0.1:<port>"
    srv.records -> list of dicts, one per request (see _record())
    srv.shutdown()

Script format: see the examples in _lab/scripts.py (conversations matched by system prompt or first user
message; one step per assistant turn).
"""
from __future__ import annotations

import argparse
import gzip
import itertools
import json
import os
import threading
import time
import uuid
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

DEFAULT_USAGE = {
    "input_tokens": 100,
    "output_tokens": 10,
    "cache_creation_input_tokens": 0,
    "cache_read_input_tokens": 0,
}


# ----------------------------------------------------------------------------
# helpers to read a request
# ----------------------------------------------------------------------------

def _system_text(body: dict) -> str:
    s = body.get("system")
    if isinstance(s, str):
        return s
    if isinstance(s, list):
        return "\n".join(b.get("text", "") for b in s if isinstance(b, dict))
    return ""


def _blocks(msg: dict) -> list[dict]:
    c = msg.get("content")
    if isinstance(c, str):
        return [{"type": "text", "text": c}]
    return [b for b in (c or []) if isinstance(b, dict)]


def _count_assistant_turns(messages: list[dict]) -> int:
    return sum(1 for m in messages if m.get("role") == "assistant")


def _count_tool_results(messages: list[dict]) -> int:
    return sum(
        1 for m in messages if m.get("role") == "user"
        for b in _blocks(m) if b.get("type") == "tool_result"
    )


def _tool_result_text(block: dict) -> str:
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(x.get("text", "") for x in c if isinstance(x, dict))
    return ""


def _last_user_summary(messages: list[dict], limit: int = 300) -> list[dict]:
    for m in reversed(messages):
        if m.get("role") == "user":
            out = []
            for b in _blocks(m):
                t = b.get("type")
                if t == "tool_result":
                    out.append({"type": t, "tool_use_id": b.get("tool_use_id"),
                                "is_error": b.get("is_error", False),
                                "text": _tool_result_text(b)[:limit]})
                elif t == "text":
                    out.append({"type": t, "text": b.get("text", "")[:limit]})
                else:
                    out.append({"type": t})
            return out
    return []


def _estimate_tokens(body: dict) -> int:
    return max(1, len(json.dumps(body)) // 4)


# ----------------------------------------------------------------------------
# script handling
# ----------------------------------------------------------------------------

class Script:
    """Wraps the JSON script. Re-read from disk on every request when given a path,
    so a running server can be re-scripted by editing the file."""

    def __init__(self, source: dict | str | None):
        self._source = source

    def load(self) -> dict:
        src = self._source
        if src is None:
            src = os.environ.get("FAKE_API_SCRIPT")
        if src is None:
            return {}
        if isinstance(src, dict):
            return src
        with open(src) as f:
            return json.load(f)


def _matches(match: dict | None, body: dict) -> bool:
    if not match:
        return True  # catch-all conversation
    system = _system_text(body)
    tools = [t.get("name") for t in body.get("tools") or []]
    first_user = ""
    for m in body.get("messages") or []:
        if m.get("role") == "user":
            first_user = "".join(b.get("text", "") for b in _blocks(m) if b.get("type") == "text")
            break
    if "system_contains" in match and match["system_contains"] not in system:
        return False
    if "system_not_contains" in match and match["system_not_contains"] in system:
        return False
    if "first_user_contains" in match and match["first_user_contains"] not in first_user:
        return False
    if "has_tool" in match and match["has_tool"] not in tools:
        return False
    if "lacks_tool" in match and match["lacks_tool"] in tools:
        return False
    if "model_contains" in match and match["model_contains"] not in (body.get("model") or ""):
        return False
    if "has_tools" in match and bool(tools) != bool(match["has_tools"]):
        return False
    return True


def classify(script: dict, body: dict) -> tuple[str, dict | None]:
    """Return (conversation_name, conversation_dict) or ("side", None)."""
    convs = script.get("conversations")
    if convs is None and "steps" in script:
        convs = [{"name": "main", "steps": script["steps"]}]
    convs = convs or []
    has_tools = bool(body.get("tools"))
    for conv in convs:
        match = conv.get("match")
        # A conversation without an explicit has_tools rule only takes tool-bearing
        # requests; tool-less requests are side calls (title, quota, etc.).
        if not has_tools and not (match and "has_tools" in match):
            continue
        if _matches(match, body):
            return conv.get("name", "main"), conv
    return "side", None


def build_response(script: dict, conv_name: str, conv: dict | None, body: dict) -> dict:
    """Return a dict: {content:[...], stop_reason, usage, step}."""
    messages = body.get("messages") or []
    default_usage = {**DEFAULT_USAGE, **(script.get("default_usage") or {})}
    if conv is None:
        text = script.get("side_text", "Fake side response")
        usage = {**default_usage, **(script.get("side_usage") or {})}
        return {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
                "usage": usage, "step": None}

    rule = conv.get("step_rule") or script.get("step_rule") or "assistant_turns"
    step = _count_tool_results(messages) if rule == "tool_results" else _count_assistant_turns(messages)
    steps = conv.get("steps") or []
    if step < len(steps):
        spec = steps[step]
    else:
        spec = {"text": conv.get("exhausted_text") or script.get("exhausted_text")
                or f"[fake api] script for '{conv_name}' exhausted at step {step}"}

    content: list[dict] = []
    if "content" in spec:
        content = json.loads(json.dumps(spec["content"]))
    else:
        if spec.get("text") is not None:
            content.append({"type": "text", "text": spec["text"]})
        tus = spec.get("tool_use") or []
        if isinstance(tus, dict):
            tus = [tus]
        for i, tu in enumerate(tus):
            content.append({"type": "tool_use", "name": tu["name"], "input": tu.get("input", {}),
                            "id": tu.get("id")})
    # deterministic ids: retries of the same request get the same ids
    for i, b in enumerate(content):
        if b.get("type") == "tool_use" and not b.get("id"):
            b["id"] = f"toolu_fake_{conv_name}_{step:02d}_{i}"
    has_tool_use = any(b.get("type") == "tool_use" for b in content)
    stop_reason = spec.get("stop_reason") or ("tool_use" if has_tool_use else "end_turn")
    usage = {**default_usage, **(conv.get("usage") or {}), **(spec.get("usage") or {})}
    return {"content": content, "stop_reason": stop_reason, "usage": usage, "step": step,
            "delay_ms": spec.get("delay_ms", 0)}


# ----------------------------------------------------------------------------
# HTTP server
# ----------------------------------------------------------------------------

class FakeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, script: Script, log_path: str | None, dump_dir: str | None,
                 stream_chunk: int = 40):
        super().__init__(addr, Handler)
        self.script = script
        self.log_path = log_path
        self.dump_dir = dump_dir
        self.stream_chunk = stream_chunk
        self.records: list[dict] = []
        self.lock = threading.Lock()
        self.counter = itertools.count(1)
        if dump_dir:
            os.makedirs(dump_dir, exist_ok=True)

    @property
    def url(self) -> str:
        host, port = self.server_address[:2]
        return f"http://{host}:{port}"

    def record(self, rec: dict, body: Any) -> None:
        with self.lock:
            n = next(self.counter)
            rec["n"] = n
            rec["body"] = body  # kept in memory for tests, not written to JSONL
            self.records.append(rec)
            line = {k: v for k, v in rec.items() if k != "body"}
            if self.log_path:
                with open(self.log_path, "a") as f:
                    f.write(json.dumps(line) + "\n")
            if self.dump_dir and body is not None:
                with open(os.path.join(self.dump_dir, f"{n:04d}_{rec['method']}_{rec['path'].strip('/').replace('/', '_').split('?')[0]}.json"), "w") as f:
                    json.dump(body, f, indent=1)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: FakeServer

    def log_message(self, fmt, *args):  # silence default stderr logging
        pass

    # -- plumbing ------------------------------------------------------------
    def _read_body(self) -> bytes:
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            data = b""
            while True:
                size = int(self.rfile.readline().strip().split(b";")[0], 16)
                if size == 0:
                    self.rfile.readline()
                    break
                data += self.rfile.read(size)
                self.rfile.readline()
        else:
            n = int(self.headers.get("Content-Length") or 0)
            data = self.rfile.read(n) if n else b""
        enc = (self.headers.get("Content-Encoding") or "").lower()
        if enc == "gzip":
            data = gzip.decompress(data)
        elif enc == "deflate":
            data = zlib.decompress(data)
        return data

    def _json(self, status: int, obj: Any, extra_headers: dict | None = None) -> None:
        raw = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("request-id", "req_fake_" + uuid.uuid4().hex[:20])
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _base_rec(self, body_raw: bytes) -> dict:
        return {"ts": time.time(), "method": self.command, "path": self.path,
                "ua": self.headers.get("User-Agent"),
                "anthropic_beta": self.headers.get("anthropic-beta"),
                "x_app": self.headers.get("x-app"),
                "content_type": self.headers.get("Content-Type"),
                "body_len": len(body_raw)}

    # -- verbs -----------------------------------------------------------------
    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()
        self.server.record({**self._base_rec(b""), "status": 200}, None)

    def do_GET(self):
        self._dispatch(b"")

    def do_POST(self):
        self._dispatch(self._read_body())

    def do_PUT(self):
        self._dispatch(self._read_body())

    def do_DELETE(self):
        self._dispatch(self._read_body())

    def _dispatch(self, raw: bytes):
        rec = self._base_rec(raw)
        try:
            body = json.loads(raw) if raw else None
        except Exception:
            body = None
            rec["body_preview"] = raw[:200].decode("latin-1")
        path = self.path.split("?")[0]
        try:
            if self.command == "POST" and path == "/v1/messages":
                return self._messages(rec, body or {})
            if self.command == "POST" and path == "/v1/messages/count_tokens":
                n = _estimate_tokens(body or {})
                rec.update(status=200, kind="count_tokens", response={"input_tokens": n})
                self.server.record(rec, body)
                return self._json(200, {"input_tokens": n})
            if self.command == "GET" and path == "/v1/models":
                models = [{"type": "model", "id": m, "display_name": m, "created_at": "2026-01-01T00:00:00Z"}
                          for m in ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-4-5")]
                rec.update(status=200, kind="models")
                self.server.record(rec, body)
                return self._json(200, {"data": models, "has_more": False,
                                        "first_id": models[0]["id"], "last_id": models[-1]["id"]})
            if path in ("/", "/api/hello"):
                rec.update(status=200, kind="hello")
                self.server.record(rec, body)
                return self._json(200, {"message": "hello"})
            if path.startswith("/api/event_logging"):
                rec.update(status=200, kind="event_logging")
                self.server.record(rec, None)  # don't keep telemetry payloads
                return self._json(200, {})
            # everything else: 404 in Anthropic error shape
            rec.update(status=404, kind="unknown")
            self.server.record(rec, body)
            return self._json(404, {"type": "error", "error": {"type": "not_found_error",
                                                              "message": f"fake api: no route {self.command} {path}"}})
        except (BrokenPipeError, ConnectionResetError):
            pass

    # -- /v1/messages ---------------------------------------------------------
    def _messages(self, rec: dict, body: dict):
        script = self.server.script.load()
        conv_name, conv = classify(script, body)
        resp = build_response(script, conv_name, conv, body)
        messages = body.get("messages") or []
        rec.update({
            "kind": "messages",
            "conversation": conv_name,
            "step": resp["step"],
            "model": body.get("model"),
            "stream": bool(body.get("stream")),
            "max_tokens": body.get("max_tokens"),
            "n_messages": len(messages),
            "tools": [t.get("name") for t in body.get("tools") or []],
            "system_head": _system_text(body)[:160],
            "last_user": _last_user_summary(messages),
            "response": {"content": [
                {"type": b["type"], **({"text": b["text"][:200]} if b["type"] == "text" else {}),
                 **({"name": b.get("name"), "id": b.get("id"), "input": b.get("input")} if b["type"] == "tool_use" else {})}
                for b in resp["content"]], "stop_reason": resp["stop_reason"], "usage": resp["usage"]},
            "status": 200,
        })
        self.server.record(rec, body)
        if resp.get("delay_ms"):
            time.sleep(resp["delay_ms"] / 1000)
        msg_id = "msg_fake_" + uuid.uuid4().hex[:20]
        model = body.get("model") or "claude-sonnet-5-5"
        if body.get("stream"):
            return self._stream(msg_id, model, resp)
        message = {"id": msg_id, "type": "message", "role": "assistant", "model": model,
                   "content": resp["content"], "stop_reason": resp["stop_reason"],
                   "stop_sequence": None, "usage": resp["usage"]}
        return self._json(200, message)

    def _stream(self, msg_id: str, model: str, resp: dict):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("request-id", "req_fake_" + uuid.uuid4().hex[:20])
        self.end_headers()

        def ev(name: str, data: dict):
            payload = f"event: {name}\ndata: {json.dumps(data)}\n\n".encode()
            self.wfile.write(f"{len(payload):x}\r\n".encode() + payload + b"\r\n")
            self.wfile.flush()

        u = resp["usage"]
        start_usage = {"input_tokens": u["input_tokens"],
                       "cache_creation_input_tokens": u["cache_creation_input_tokens"],
                       "cache_read_input_tokens": u["cache_read_input_tokens"],
                       "output_tokens": 1}
        ev("message_start", {"type": "message_start", "message": {
            "id": msg_id, "type": "message", "role": "assistant", "model": model, "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": start_usage}})
        ev("ping", {"type": "ping"})
        step = self.server.stream_chunk
        for idx, block in enumerate(resp["content"]):
            t = block["type"]
            if t == "text":
                ev("content_block_start", {"type": "content_block_start", "index": idx,
                                           "content_block": {"type": "text", "text": ""}})
                text = block["text"]
                for i in range(0, max(len(text), 1), step):
                    ev("content_block_delta", {"type": "content_block_delta", "index": idx,
                                               "delta": {"type": "text_delta", "text": text[i:i + step]}})
            elif t == "tool_use":
                ev("content_block_start", {"type": "content_block_start", "index": idx,
                                           "content_block": {"type": "tool_use", "id": block["id"],
                                                             "name": block["name"], "input": {}}})
                js = json.dumps(block.get("input", {}))
                for i in range(0, len(js), step):
                    ev("content_block_delta", {"type": "content_block_delta", "index": idx,
                                               "delta": {"type": "input_json_delta", "partial_json": js[i:i + step]}})
            elif t == "thinking":
                ev("content_block_start", {"type": "content_block_start", "index": idx,
                                           "content_block": {"type": "thinking", "thinking": "", "signature": ""}})
                ev("content_block_delta", {"type": "content_block_delta", "index": idx,
                                           "delta": {"type": "thinking_delta", "thinking": block.get("thinking", "")}})
                ev("content_block_delta", {"type": "content_block_delta", "index": idx,
                                           "delta": {"type": "signature_delta", "signature": block.get("signature", "fake")}})
            else:
                raise ValueError(f"unsupported block type in script: {t}")
            ev("content_block_stop", {"type": "content_block_stop", "index": idx})
        # Like the current real API, message_delta carries the final cumulative usage.
        ev("message_delta", {"type": "message_delta",
                             "delta": {"stop_reason": resp["stop_reason"], "stop_sequence": None},
                             "usage": {"input_tokens": u["input_tokens"],
                                       "cache_creation_input_tokens": u["cache_creation_input_tokens"],
                                       "cache_read_input_tokens": u["cache_read_input_tokens"],
                                       "output_tokens": u["output_tokens"]}})
        ev("message_stop", {"type": "message_stop"})
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()


def start_server(script: dict | str | None = None, *, host: str = "127.0.0.1", port: int = 0,
                 log_path: str | None = None, dump_dir: str | None = None) -> FakeServer:
    srv = FakeServer((host, port), Script(script), log_path, dump_dir)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--script", default=os.environ.get("FAKE_API_SCRIPT"), help="path to JSON script (re-read per request)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("FAKE_API_PORT", "8765")))
    ap.add_argument("--log", default=os.environ.get("FAKE_API_LOG", "requests.jsonl"))
    ap.add_argument("--dump-dir", default=os.environ.get("FAKE_API_DUMP_DIR"))
    a = ap.parse_args()
    srv = FakeServer((a.host, a.port), Script(a.script), a.log, a.dump_dir)
    print(f"fake Messages API on {srv.url} script={a.script} log={a.log}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
