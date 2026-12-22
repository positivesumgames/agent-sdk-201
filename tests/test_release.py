"""Fast checks that require neither a model nor local network access."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from claude_agent_sdk import AssistantMessage, UserMessage, ToolUseBlock, ToolResultBlock, TextBlock
from solutions import run, ledger, tools
from _lab import common, runner
import demo


class Release(unittest.TestCase):
    def test_gate(self):
        ask = AssistantMessage([ToolUseBlock("review", "Agent", {"subagent_type":"reviewer"})], "test")
        claim = AssistantMessage([TextBlock("VERDICT: pass")], "test")
        def foreground(v):
            return UserMessage([ToolResultBlock("review", "VERDICT: " + v)])
        def background(v):
            return AssistantMessage([TextBlock("VERDICT: " + v)], "test", parent_tool_use_id="review")
        for msgs, expected in [([],False), ([claim],False), ([ask,claim],False),
                               ([ask,foreground("pass")],True), ([ask,background("pass")],True),
                               ([ask,background("fail"),claim],False),
                               ([ask,foreground("pass"),background("fail")],False)]:
            with self.subTest(expected=expected, n=len(msgs)):
                self.assertEqual(run.ticket_done(msgs), expected)

    def test_mixed_sessions(self):
        data = [{"session_id":sid,"total_cost_usd":v} for sid,v in
                [("A",.125),("B",.5),("A",.375),("A",.375)]]
        self.assertEqual(ledger.call_costs(data),[.125,.5,.25,0])
        self.assertEqual(ledger.call_costs([]),[])

    def test_tracker(self):
        for value, bad in [(" shop-142 ",False),("unknown",True),(None,True),("",True)]:
            res = asyncio.run(tools.get_ticket.handler({"ticket_id":value}))
            self.assertEqual(res.get("is_error",False),bad)

    def test_output(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{"EXAMPLE_TOKEN":"private-fixture-234"}):
            f = Path(d)/"output"
            runner._stderr_sink(f,None)("message private-fixture-234")
            self.assertEqual(f.read_text().strip(),"message [masked]")
            self.assertEqual(json.loads(common.redact(json.dumps(["private-fixture-234"]))),["[masked]"])

    def test_isolation(self):
        env = {"OTEL_SERVICE_NAME":"bad","TRACEPARENT":"bad","CLAUDE_CONFIG_DIR":"bad","PATH":"ok"}
        self.assertEqual(set(common.inherited_session_vars(env)),set(env)-{"PATH"})

    def test_failure_identity(self):
        rows = [{"id":str(i),"ok":True} for i in range(23)]
        rows.extend({"id":key,"ok":False} for key in sorted(demo.EXPECTED))
        demo.check_rows(rows, True)
        rows[0]["ok"],rows[-1]["ok"] = False,True
        with self.assertRaises(SystemExit):
            demo.check_rows(rows, True)
        with self.assertRaises(SystemExit):
            demo.check_rows([], False)
