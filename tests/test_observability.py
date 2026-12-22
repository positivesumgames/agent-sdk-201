import json
import os
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch
from observability import review


class EvaluationTest(unittest.TestCase):
    def test_two_rules(self):
        self.assertEqual(review.evaluate("exists"),dict(correct=5,total=8,false_closes=3,false_holds=0))
        self.assertEqual(review.evaluate("same-patch"),dict(correct=8,total=8,false_closes=0,false_holds=0))
        self.assertFalse(review.decide({}, "same-patch"))
        with self.assertRaises(ValueError):
            review.decide({},"other")

    def test_trace(self):
        with TemporaryDirectory() as directory:
            p = Path(directory)/"trace"
            tool = dict(name="claude_code.tool",id="x",parent=None,start=0,end=1300000,
                        attrs={"prompt":"do not export"})
            refusal = dict(name="claude_code.tool.blocked_on_user",id="y",parent="x",attrs={"decision":"reject"})
            def put(*spans):
                p.write_text("".join(json.dumps(span)+"\n" for span in spans))
            put(tool,refusal)
            self.assertEqual(review.summarize(p),dict(tools=1,rejected=1,executed=0,unknown=0,median_tool_ms=1.3))
            put(tool)
            self.assertEqual(review.summarize(p)["unknown"],1)
            for rows in [(),(tool,tool),(tool,refusal,dict(parent="x",name="claude_code.tool.execution"))]:
                put(*rows)
                with self.assertRaises(ValueError):
                    review.summarize(p)

    def test_export_contract(self):
        client = MagicMock()
        remote = client.get_dataset.return_value
        remote.items = [SimpleNamespace(**it) for it in review.dataset()]
        scores = {}
        def experiment(name,task,evaluators):
            scores[name] = []
            for item in remote.items:
                output = task(item=item)
                scores[name].append([fn(output=output, expected_output=item.expected_output).value for fn in evaluators])
            return SimpleNamespace(format=lambda: name)
        remote.run_experiment.side_effect = experiment
        review.export(client,SimpleNamespace,{"tools":12},"test")
        self.assertEqual(client.create_dataset_item.call_count,8)
        self.assertEqual(client.start_as_current_observation.call_count,17)
        self.assertEqual(sum(x[1] for x in scores["exists"]),3)
        self.assertEqual(sum(x[0] for x in scores["same-patch"]),8)
        remote.items = []
        with self.assertRaises(RuntimeError):
            review.export(client,SimpleNamespace,None,"partial")

    def test_no_credentials(self):
        with patch.dict(os.environ,{},clear=True),patch("sys.argv",["review.py","--publish"]),patch("sys.stderr"):
            with self.assertRaises(SystemExit) as error:
                review.main()
            self.assertEqual(error.exception.code,2)
