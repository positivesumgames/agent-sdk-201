import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import shutil
import demo


class Curriculum(unittest.TestCase):
    def test_skip_resume_and_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in demo.INPUTS + ("answers",):
                src = demo.ROOT / name
                if src.is_dir():
                    shutil.copytree(src, root/name)
                else:
                    shutil.copyfile(src, root/name)
            def run(*args, words=""):
                return subprocess.run([sys.executable,"lab.py",*args],cwd=root,input=words,
                                      capture_output=True,text=True,check=True,timeout=30).stdout
            run("mode","teach")
            self.assertIn("teach me",run("mode"))
            run("skip","6")
            run("expect","m3-y1","block","-",words="No network needed.\n")
            self.assertEqual((root/"fixbot/guard.py").read_bytes(),(root/"solutions/guard_capstone.py").read_bytes())
            ids = [r["id"] for r in json.loads((root/"suite/guard.json").read_text())["cases"]]
            self.assertEqual(len(ids),14)
            self.assertEqual(ids.count("m3-y1"),1)
            self.assertTrue((root/".lab/progress.json").exists())
            self.assertTrue(run("status").strip())

    def test_fresh_checkout(self):
        self.assertEqual((demo.ROOT/"_lab/starter/agent.py").read_bytes(),
                         (demo.ROOT/"fixbot/agent.py").read_bytes())
        self.assertEqual(len(json.loads((demo.ROOT/"suite/guard.json").read_text())["cases"]),13)
